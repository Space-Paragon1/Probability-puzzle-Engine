"""Exact solver by enumeration of the joint state space.

Independent variables are enumerated with :func:`itertools.product` and integer
weights over a common denominator, so no floating point is involved. Dependent
variables (conditional tables, draws without replacement) are enumerated depth first
and zero-probability branches are pruned.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterator
from fractions import Fraction
from itertools import product

from ppe.core.evaluate import Fn, Pred
from ppe.core.model import Assignment, Model, Value
from ppe.core.result import TargetTable


def _int_weights(probs: tuple[Fraction, ...]) -> tuple[list[int], int]:
    """Probabilities as integers over their least common denominator."""
    den = math.lcm(*(p.denominator for p in probs))
    return [int(p * den) for p in probs], den


def iter_weighted_states(model: Model) -> Iterator[tuple[Assignment, int]]:
    """Yield ``(assignment, integer weight)``; weights share the denominator returned by
    :func:`state_denominator`. Only states with positive probability are produced."""
    if model.independent:
        lists: list[list[tuple[Value, int]]] = []
        for v in model.vars:
            assert v.probs is not None
            ws, _ = _int_weights(v.probs)
            lists.append([(x, w) for x, w in zip(v.values, ws, strict=True) if w])
        if not model.weighted:
            for values in product(*(tuple(x for x, _ in lst) for lst in lists)):
                yield values, 1
            return
        for pairs in product(*lists):
            w = 1
            for _, wi in pairs:
                w *= wi
            yield tuple(x for x, _ in pairs), w
        return
    yield from _dfs(model)


def state_denominator(model: Model) -> int:
    """Denominator for the integer weights from :func:`iter_weighted_states`."""
    if model.independent:
        den = 1
        for v in model.vars:
            assert v.probs is not None
            if model.weighted:
                den *= _int_weights(v.probs)[1]
            else:
                den *= sum(1 for p in v.probs if p)
        return den
    return _dfs_denominator(model)


def _dfs_denominator(model: Model) -> int:
    den = 1
    for v in model.vars:
        if v.probs is not None:
            den *= _int_weights(v.probs)[1]
        elif v.cpt is not None:
            den *= math.lcm(*(_int_weights(ps)[1] for ps in v.cpt.values()))
        else:
            assert v.draw is not None
            den *= v.draw.population - v.draw_pos
    return den


def _dfs(model: Model) -> Iterator[tuple[Assignment, int]]:
    """Depth-first enumeration with exact integer weights for dependent models."""
    n = model.n
    # Per-level multiplier so that every level's probability becomes an integer.
    level_den: list[int] = []
    for v in model.vars:
        if v.probs is not None:
            level_den.append(_int_weights(v.probs)[1])
        elif v.cpt is not None:
            level_den.append(math.lcm(*(_int_weights(ps)[1] for ps in v.cpt.values())))
        else:
            assert v.draw is not None
            level_den.append(v.draw.population - v.draw_pos)
    prefix: list[Value] = []

    def rec(i: int, w: int) -> Iterator[tuple[Assignment, int]]:
        if i == n:
            yield tuple(prefix), w
            return
        v = model.vars[i]
        for j, p in model.distribution(i, prefix):
            wi = p * level_den[i]
            assert wi.denominator == 1
            prefix.append(v.values[j])
            yield from rec(i + 1, w * wi.numerator)
            prefix.pop()

    yield from rec(0, 1)


def enumerate_table(
    model: Model,
    given: Pred,
    target: Fn,
    *,
    trace: bool = False,
    max_trace: int = 50,
) -> TargetTable:
    """Exact :class:`TargetTable` by full enumeration."""
    by_value: dict[Value, int] = defaultdict(int)
    total = given_n = hit_n = 0
    given_w = 0
    given_states: list[dict[str, str]] = []
    hit_states: list[dict[str, str]] = []
    for a, w in iter_weighted_states(model):
        total += 1
        if not given(a):
            continue
        given_n += 1
        given_w += w
        t = target(a)
        by_value[t] += w
        if t:
            hit_n += 1
        if trace:
            if len(given_states) < max_trace:
                given_states.append(model.raw_assignment(a))
            if t and len(hit_states) < max_trace:
                hit_states.append(model.raw_assignment(a))
    den = state_denominator(model)
    return TargetTable(
        mass_given=Fraction(given_w, den),
        by_value={v: Fraction(w, den) for v, w in by_value.items()},
        counts={"total": total, "given": given_n, "hit": hit_n},
        given_states=given_states if trace else None,
        hit_states=hit_states if trace else None,
    )
