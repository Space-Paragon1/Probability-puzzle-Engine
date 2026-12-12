"""Monte Carlo estimation of P(query | constraints) and E[expr | constraints].

States are drawn by ancestral sampling: each variable is sampled from its distribution
given the variables before it, so conditional tables and draws without replacement
are handled exactly as the exact solvers see them.

Two samplers are used:

* **rejection** keeps the states that satisfy the constraints;
* **likelihood weighting** is used when the constraints pin variables to a value or a
  set of values (``value_eq``, ``in_set``, at the top level). Those variables are
  sampled only from the allowed values and the state is weighted by the probability of
  that restriction. No sample is thrown away for them, which matters when the evidence
  is rare (a positive test for a rare disease, say).

The estimate comes with a Wilson score interval (probabilities) or a normal interval
(expectations); weighted estimates use the delta-method variance of the ratio Σwt / Σw.

With NumPy installed (the ``fast`` extra) large runs are vectorised; see
:mod:`ppe.core.monte_carlo_np`.
"""

from __future__ import annotations

import math
import random
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from fractions import Fraction
from statistics import NormalDist
from typing import Any, Literal

from ppe.core.evaluate import Compiler, Fn, Pred
from ppe.core.model import Model, Value
from ppe.core.result import Status
from ppe.dsl.schema import (
    VALUE_QUERY_TYPES,
    AndEvent,
    DistributionQuery,
    EventNode,
    InSet,
    PuzzleSpec,
    ValueConstraint,
    VarianceQuery,
)

#: Upper bound on samples × variables for one call (keeps a request bounded).
MAX_WORK = 50_000_000
LOW_ACCEPTANCE = 0.01
BATCH = 1_000

Sampler = Literal["auto", "rejection", "likelihood_weighting"]
Engine = Literal["auto", "python", "numpy"]


@dataclass(frozen=True)
class MonteCarloResult:
    probability: float | None
    confidence_interval: tuple[float, float] | None
    confidence_level: float
    counts: dict[str, int]  # trials, given_hits, query_hits
    status: Status | Literal["no_accepted_samples"] = "ok"
    kind: Literal["probability", "expectation"] = "probability"
    value: float | None = None
    effective_sample_size: float = 0.0
    acceptance_rate: float = 0.0
    sampler: Literal["rejection", "likelihood_weighting"] = "rejection"
    stopped_early: bool = False
    warnings: tuple[str, ...] = ()
    method: Literal["monte_carlo"] = "monte_carlo"
    engine: Literal["python", "numpy"] = field(default="python", compare=False)
    reason: str = ""
    elapsed_seconds: float = field(default=0.0, compare=False)

    @property
    def estimate(self) -> float | None:
        return self.probability if self.kind == "probability" else self.value


def z_score(confidence: float) -> float:
    """Two-sided normal quantile, e.g. 1.96 for 0.95."""
    if not 0 < confidence < 1:
        raise ValueError("confidence must be between 0 and 1")
    return NormalDist().inv_cdf((1 + confidence) / 2)


def wilson_interval(p_hat: float, n: float, confidence: float) -> tuple[float, float]:
    """Wilson score interval for a proportion ``p_hat`` from ``n`` (effective) trials."""
    if n <= 0:
        return (0.0, 1.0)
    z = z_score(confidence)
    denom = 1 + z * z / n
    centre = (p_hat + z * z / (2 * n)) / denom
    margin = z * math.sqrt(max(0.0, p_hat * (1 - p_hat) / n + z * z / (4 * n * n))) / denom
    return (max(0.0, centre - margin), min(1.0, centre + margin))


def _wilson_ci(hits: int, trials: int, confidence: float) -> tuple[float, float]:
    """Wilson interval from integer counts (kept for backwards compatibility)."""
    return wilson_interval(hits / trials if trials else 0.0, trials, confidence)


def _z_score(confidence: float) -> float:  # backwards-compatible name
    return z_score(confidence)


def _evidence(spec: PuzzleSpec, model: Model) -> tuple[dict[int, frozenset[int]], list[EventNode]]:
    """Split top-level constraints into pinned-variable evidence and the rest."""
    allowed: dict[int, frozenset[int]] = {}
    rest: list[EventNode] = []
    stack: list[EventNode] = list(spec.constraints)
    while stack:
        c = stack.pop()
        if isinstance(c, AndEvent):
            stack.extend(c.args)
            continue
        if isinstance(c, (ValueConstraint, InSet)):
            i = model.index[c.var]
            raws = [c.value] if isinstance(c, ValueConstraint) else c.values
            js = frozenset(model.vars[i].domain.index(r) for r in raws)
            allowed[i] = allowed[i] & js if i in allowed else js
            continue
        rest.append(c)
    return allowed, rest


def _interval(
    is_prob: bool,
    weighted: bool,
    n: int,
    sw: float,
    sw2: float,
    swt: float,
    s2t: float,
    s2tt: float,
    confidence: float,
) -> tuple[float, float]:
    """Confidence interval for the (self-normalised) weighted mean Σwt / Σw.

    Unweighted probabilities use the Wilson score interval. Otherwise the delta-method
    variance Σ w²(t − m)² / (Σw)² is used, which reduces to s²/n without weights.
    """
    mean = swt / sw
    if is_prob and not weighted:
        return wilson_interval(mean, n, confidence)
    var = max(0.0, s2tt - 2 * mean * s2t + mean * mean * sw2) / (sw * sw)
    half = z_score(confidence) * math.sqrt(var)
    lo, hi = mean - half, mean + half
    if is_prob:
        lo, hi = max(0.0, lo), min(1.0, hi)
    return (lo, hi)


def _halfwidth(
    is_prob: bool, weighted: bool, n: int, sums: dict[str, float], confidence: float
) -> float:
    lo, hi = _interval(
        is_prob,
        weighted,
        n,
        sums["sw"],
        sums["sw2"],
        sums["swt"],
        sums["s2t"],
        sums["s2tt"],
        confidence,
    )
    return (hi - lo) / 2


NUMPY_MIN_SAMPLES = 20_000


def _try_numpy(
    engine: Engine,
    puzzle: PuzzleSpec,
    model: Model,
    allowed: dict[int, frozenset[int]],
    checks: list[EventNode],
    n_samples: int,
    seed: int | None,
    target_halfwidth: float | None,
    max_seconds: float | None,
    halfwidth: Callable[[int, dict[str, float]], float],
) -> dict[str, Any] | None:
    """Run the NumPy sampler when requested or worthwhile; ``None`` means use Python."""
    if engine == "python" or (engine == "auto" and n_samples < NUMPY_MIN_SAMPLES):
        return None
    try:
        from ppe.core.monte_carlo_np import NotVectorizable, run_numpy
    except ImportError:
        if engine == "numpy":
            raise ImportError(
                "engine='numpy' needs NumPy: pip install 'probability-puzzle-engine[fast]'"
            ) from None
        return None
    try:
        return run_numpy(
            puzzle,
            model,
            allowed,
            checks,
            n_samples,
            seed,
            target_halfwidth,
            max_seconds,
            halfwidth,
        )
    except NotVectorizable:
        if engine == "numpy":
            raise
        return None


class _Sampler:
    def __init__(self, model: Model, rng: random.Random, allowed: dict[int, frozenset[int]]):
        self.model = model
        self.rng = rng
        self.allowed = allowed
        # Precompute float tables for independent variables.
        self.static: dict[int, tuple[list[int], list[float]]] = {}
        for v in model.vars:
            if v.probs is not None:
                js = [
                    j
                    for j, p in enumerate(v.probs)
                    if p and (v.index not in allowed or j in allowed[v.index])
                ]
                cum: list[float] = []
                acc = 0.0
                for j in js:
                    acc += float(v.probs[j])
                    cum.append(acc)
                self.static[v.index] = (js, cum)

    def sample(self) -> tuple[tuple[Value, ...], float]:
        model, rng = self.model, self.rng
        out: list[Value] = []
        w = 1.0
        for v in model.vars:
            st = self.static.get(v.index)
            if st is not None:
                js, cum = st
                if not js:
                    return tuple(out), 0.0
                total = cum[-1]
                if v.index in self.allowed:
                    w *= total
                (j,) = rng.choices(js, cum_weights=cum, k=1) if len(js) > 1 else (js[0],)
                out.append(v.values[j])
                continue
            dist = model.distribution(v.index, out)
            if v.index in self.allowed:
                ok = self.allowed[v.index]
                dist = [(j, p) for j, p in dist if j in ok]
                mass = float(sum((p for _, p in dist), Fraction(0)))
                if mass == 0:
                    return tuple(out), 0.0
                w *= mass
            js2 = [j for j, _ in dist]
            ws2 = [float(p) for _, p in dist]
            (j,) = rng.choices(js2, weights=ws2, k=1)
            out.append(v.values[j])
        return tuple(out), w


def solve_monte_carlo(
    puzzle: PuzzleSpec,
    n_samples: int = 10_000,
    confidence: float = 0.95,
    seed: int | None = None,
    *,
    sampler: Sampler = "auto",
    target_halfwidth: float | None = None,
    max_seconds: float | None = None,
    engine: Engine = "auto",
) -> MonteCarloResult:
    """Estimate the answer to ``puzzle`` from at most ``n_samples`` samples.

    With ``target_halfwidth`` sampling stops as soon as the confidence interval is that
    narrow (checked every 1,000 samples). ``max_seconds`` caps the wall-clock time.

    ``engine="numpy"`` uses the vectorised sampler (needs NumPy); ``"auto"`` picks it for
    runs of at least 20,000 samples when NumPy is installed and the puzzle can be
    vectorised, and otherwise uses the pure-Python sampler.
    """
    if isinstance(puzzle.query, (VarianceQuery, DistributionQuery)):
        raise ValueError("Monte Carlo supports probability and expectation queries only")
    model = Model.from_spec(puzzle)
    if n_samples * max(1, model.n) > MAX_WORK:
        n_samples = max(1, MAX_WORK // max(1, model.n))
    rng = random.Random(seed)
    allowed, rest = _evidence(puzzle, model)
    use_lw = bool(allowed) and sampler != "rejection"
    if sampler == "likelihood_weighting" and not allowed:
        use_lw = False
    smp = _Sampler(model, rng, allowed if use_lw else {})
    comp = Compiler(model)
    checks: list[EventNode] = rest if use_lw else list(puzzle.constraints)
    preds: list[Pred] = [comp.event(c) for c in checks]
    is_prob = not isinstance(puzzle.query, VALUE_QUERY_TYPES)
    if isinstance(puzzle.query, VALUE_QUERY_TYPES):
        target: Fn = comp.expr(puzzle.query.expr)
    else:
        qp = comp.event(puzzle.query)
        target = lambda a: 1 if qp(a) else 0  # noqa: E731

    start = time.perf_counter()
    trials = accepted = hits = 0
    sw = sw2 = swt = swt2 = s2t = s2tt = 0.0
    stopped_early = False
    vec = _try_numpy(
        engine,
        puzzle,
        model,
        allowed if use_lw else {},
        checks,
        n_samples,
        seed,
        target_halfwidth,
        max_seconds,
        lambda n, s: _halfwidth(is_prob, use_lw, n, s, confidence),
    )
    if vec is not None:
        trials, accepted, hits, stopped_early = (
            vec["trials"],
            vec["accepted"],
            vec["hits"],
            vec["stopped"],
        )
        sw, sw2, swt, swt2, s2t, s2tt = (
            vec[k] for k in ("sw", "sw2", "swt", "swt2", "s2t", "s2tt")
        )
    while vec is None and trials < n_samples:
        batch = min(BATCH, n_samples - trials)
        for _ in range(batch):
            a, w = smp.sample()
            trials += 1
            if w == 0.0 or not all(p(a) for p in preds):
                continue
            accepted += 1
            t = float(target(a))
            if t:
                hits += 1
            sw += w
            sw2 += w * w
            swt += w * t
            swt2 += w * t * t
            s2t += w * w * t
            s2tt += w * w * t * t
        if max_seconds is not None and time.perf_counter() - start > max_seconds:
            stopped_early = trials < n_samples
            break
        if target_halfwidth is not None and accepted >= BATCH and sw > 0:
            lo, hi = _interval(is_prob, use_lw, accepted, sw, sw2, swt, s2t, s2tt, confidence)
            if (hi - lo) / 2 <= target_halfwidth:
                stopped_early = trials < n_samples
                break

    elapsed = time.perf_counter() - start
    used: Literal["python", "numpy"] = "python" if vec is None else "numpy"
    counts = {"trials": trials, "given_hits": accepted, "query_hits": hits}
    acceptance = accepted / trials if trials else 0.0
    warnings: list[str] = []
    name: Literal["rejection", "likelihood_weighting"] = (
        "likelihood_weighting" if use_lw else "rejection"
    )
    reason = (
        "constraints pin variables to specific values, so those variables are sampled "
        "from the allowed values and each state is weighted (likelihood weighting)"
        if use_lw
        else "states are sampled and those violating the constraints are rejected"
    )
    if accepted == 0 or sw == 0:
        warnings.append(
            "No sample satisfied the constraints; the condition may be impossible or very "
            "rare. Try the exact solver or more samples."
        )
        return MonteCarloResult(
            probability=None,
            confidence_interval=None,
            confidence_level=confidence,
            counts=counts,
            status="no_accepted_samples",
            kind="probability" if is_prob else "expectation",
            acceptance_rate=acceptance,
            sampler=name,
            stopped_early=stopped_early,
            warnings=tuple(warnings),
            reason=reason,
            elapsed_seconds=elapsed,
            engine=used,
        )
    if acceptance < LOW_ACCEPTANCE:
        warnings.append(
            f"Only {acceptance:.2%} of samples satisfied the constraints, so the estimate "
            f"rests on {accepted:,} samples."
        )
    ess = sw * sw / sw2
    mean = swt / sw
    ci = _interval(is_prob, use_lw, accepted, sw, sw2, swt, s2t, s2tt, confidence)
    if is_prob:
        return MonteCarloResult(
            probability=mean,
            confidence_interval=ci,
            confidence_level=confidence,
            counts=counts,
            effective_sample_size=ess,
            acceptance_rate=acceptance,
            sampler=name,
            stopped_early=stopped_early,
            warnings=tuple(warnings),
            reason=reason,
            elapsed_seconds=elapsed,
            engine=used,
        )
    return MonteCarloResult(
        probability=None,
        confidence_interval=ci,
        confidence_level=confidence,
        counts=counts,
        kind="expectation",
        value=mean,
        effective_sample_size=ess,
        acceptance_rate=acceptance,
        sampler=name,
        stopped_early=stopped_early,
        warnings=tuple(warnings),
        reason=reason,
        elapsed_seconds=elapsed,
        engine=used,
    )
