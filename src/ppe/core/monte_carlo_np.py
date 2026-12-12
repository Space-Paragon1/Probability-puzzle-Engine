"""Vectorised Monte Carlo with NumPy (the optional ``fast`` extra).

States are sampled a batch at a time into an integer matrix (one column per variable,
holding value indices) and every event is evaluated as a boolean array. Independent
variables, conditional tables and draws without replacement are all supported, and
likelihood weighting is used for pinned evidence on non-draw variables. Events the
compiler cannot vectorise (``multiplicities``, mixed text/number comparisons) raise
:class:`NotVectorizable`, and :func:`ppe.core.monte_carlo.solve_monte_carlo` falls back to
the pure-Python sampler.
"""

from __future__ import annotations

import importlib
import itertools
import time
from collections.abc import Callable
from typing import Any

from ppe.core.model import Model
from ppe.dsl.schema import (
    VALUE_QUERY_TYPES,
    AbsExpr,
    AddExpr,
    AllDistinct,
    AndEvent,
    Compare,
    ConstExpr,
    CountConstraint,
    CountExpr,
    EventNode,
    ExprNode,
    Increasing,
    IndicatorExpr,
    InSet,
    MaxCompare,
    MaxExpr,
    MinCompare,
    MinExpr,
    MulExpr,
    Multiplicities,
    NotEvent,
    OrEvent,
    PuzzleSpec,
    Run,
    SubExpr,
    SumConstraint,
    SumExpr,
    ValueConstraint,
    VarCompare,
    VarExpr,
)

# NumPy is loaded dynamically: its stubs use syntax newer than the Python 3.10 target, so
# mypy treats arrays as ``Any`` here. An ImportError propagates to the caller, which then
# falls back to the pure-Python sampler.
np: Any = importlib.import_module("numpy")

IntArray = Any
BoolArray = Any
FloatArray = Any
Batch = IntArray  # shape (samples, variables): value indices
BPred = Callable[[Batch], BoolArray]
BFn = Callable[[Batch], tuple[str, IntArray]]  # ("num" | "sym", values)

BATCH = 20_000
_OPS: dict[str, Callable[[Any, Any], BoolArray]] = {
    "==": np.equal,
    "!=": np.not_equal,
    ">=": np.greater_equal,
    "<=": np.less_equal,
    ">": np.greater,
    "<": np.less,
}


class NotVectorizable(Exception):
    """The puzzle uses something the NumPy path does not support."""


class _VecCompiler:
    def __init__(self, model: Model) -> None:
        self.model = model
        symbols: dict[str, int] = {}
        self.sym: list[IntArray] = []
        self.num: list[IntArray | None] = []
        for v in model.vars:
            self.sym.append(np.array([symbols.setdefault(d, len(symbols)) for d in v.domain]))
            self.num.append(np.array(v.values, dtype=np.int64) if v.numeric else None)
        self.symbols = symbols

    def _i(self, name: str) -> int:
        return self.model.index[name]

    def _numcol(self, b: Batch, i: int) -> IntArray:
        table = self.num[i]
        if table is None:
            raise NotVectorizable(f"{self.model.vars[i].name} is not numeric")
        return table[b[:, i]]

    def _symcol(self, b: Batch, i: int) -> IntArray:
        return self.sym[i][b[:, i]]

    def _targets(self, i: int, raws: list[str]) -> IntArray:
        dom = self.model.vars[i].domain
        return np.array([dom.index(r) for r in raws if r in dom], dtype=np.int64)

    def event(self, e: EventNode) -> BPred:
        if isinstance(e, CountConstraint):
            idx = [self._i(n) for n in e.vars]
            tg = [self._targets(i, e.values) for i in idx]
            op, k = _OPS[e.op], e.k

            def count(b: Batch) -> BoolArray:
                total = sum(
                    np.isin(b[:, i], t).astype(np.int64) for i, t in zip(idx, tg, strict=True)
                )
                return op(total, k)

            return count
        if isinstance(e, ValueConstraint):
            i = self._i(e.var)
            j = self.model.vars[i].domain.index(e.value)
            return lambda b: b[:, i] == j
        if isinstance(e, InSet):
            i = self._i(e.var)
            t = self._targets(i, e.values)
            return lambda b: np.isin(b[:, i], t)
        if isinstance(e, (SumConstraint, MaxCompare, MinCompare)):
            idx = [self._i(n) for n in e.vars]
            agg: Callable[..., IntArray] = (
                np.sum
                if isinstance(e, SumConstraint)
                else np.max
                if isinstance(e, MaxCompare)
                else np.min
            )
            op, k = _OPS[e.op], e.k
            return lambda b: op(agg(np.stack([self._numcol(b, i) for i in idx], axis=1), axis=1), k)
        if isinstance(e, VarCompare):
            left, right = self.expr(VarExpr(name=e.left)), self.expr(VarExpr(name=e.right))
            return self._compare(left, e.op, right)
        if isinstance(e, AllDistinct):
            idx = [self._i(n) for n in e.vars]

            def distinct(b: Batch) -> BoolArray:
                s = np.sort(np.stack([self._symcol(b, i) for i in idx], axis=1), axis=1)
                result: BoolArray = np.all(np.diff(s, axis=1) != 0, axis=1)
                return result

            return distinct
        if isinstance(e, Increasing):
            idx = [self._i(n) for n in e.vars]
            strict = e.strict

            def inc(b: Batch) -> BoolArray:
                d = np.diff(np.stack([self._numcol(b, i) for i in idx], axis=1), axis=1)
                result: BoolArray = np.all(d > 0 if strict else d >= 0, axis=1)
                return result

            return inc
        if isinstance(e, Run):
            return self._run(e)
        if isinstance(e, Multiplicities):
            return self._multiplicities(e)
        if isinstance(e, Compare):
            return self._compare(self.expr(e.left), e.op, self.expr(e.right))
        if isinstance(e, AndEvent):
            ps = [self.event(a) for a in e.args]
            return lambda b: (
                np.logical_and.reduce([p(b) for p in ps]) if ps else np.ones(len(b), bool)
            )
        if isinstance(e, OrEvent):
            ps = [self.event(a) for a in e.args]
            return lambda b: (
                np.logical_or.reduce([p(b) for p in ps]) if ps else np.zeros(len(b), bool)
            )
        if isinstance(e, NotEvent):
            p = self.event(e.arg)
            return lambda b: ~p(b)
        raise NotVectorizable(f"{e.type} is not vectorised")

    def _run(self, e: Run) -> BPred:
        idx = [self._i(n) for n in e.vars]
        allowed: set[int] | None = None
        if e.values is not None:
            allowed = {self.symbols[v] for v in e.values if v in self.symbols}
        length = e.length

        def run(b: Batch) -> BoolArray:
            cols = [self._symcol(b, i) for i in idx]
            streak = np.zeros(len(b), dtype=np.int64)
            found = np.zeros(len(b), dtype=bool)
            prev = np.full(len(b), -1, dtype=np.int64)
            for c in cols:
                ok = np.isin(c, list(allowed)) if allowed is not None else np.ones(len(b), bool)
                same = (c == prev) & (streak > 0)
                streak = np.where(ok, np.where(same, streak + 1, 1), 0)
                prev = np.where(ok, c, -1)
                found |= streak >= length
            return found

        return run

    def _multiplicities(self, e: Multiplicities) -> BPred:
        idx = [self._i(n) for n in e.vars]
        width = len(self.symbols)
        pattern = sorted(e.pattern, reverse=True)
        if len(pattern) > width:
            return lambda b: np.zeros(len(b), dtype=bool)
        want = np.array(pattern + [0] * (width - len(pattern)), dtype=np.int64)

        def mult(b: Batch) -> BoolArray:
            counts = np.zeros((len(b), width), dtype=np.int64)
            rows = np.arange(len(b))
            for i in idx:
                np.add.at(counts, (rows, self._symcol(b, i)), 1)
            ordered = -np.sort(-counts, axis=1)
            result: BoolArray = np.all(ordered == want, axis=1)
            return result

        return mult

    def _compare(self, left: BFn, op: str, right: BFn) -> BPred:
        f = _OPS[op]

        def cmp(b: Batch) -> BoolArray:
            lk, lv = left(b)
            rk, rv = right(b)
            if lk != rk:
                raise NotVectorizable("comparison between text and numbers")
            return f(lv, rv)

        return cmp

    def expr(self, x: ExprNode) -> BFn:
        if isinstance(x, ConstExpr):
            c = x.value
            if isinstance(c, int):
                return lambda b: ("num", np.full(len(b), c, dtype=np.int64))
            sid = self.symbols.get(c, -1)
            return lambda b: ("sym", np.full(len(b), sid, dtype=np.int64))
        if isinstance(x, VarExpr):
            i = self._i(x.name)
            if self.num[i] is not None:
                return lambda b: ("num", self._numcol(b, i))
            return lambda b: ("sym", self._symcol(b, i))
        if isinstance(x, SumExpr):
            idx = [self._i(n) for n in x.vars]
            return lambda b: ("num", sum(self._numcol(b, i) for i in idx))
        if isinstance(x, CountExpr):
            idx = [self._i(n) for n in x.vars]
            tg = [self._targets(i, x.values) for i in idx]
            return lambda b: (
                "num",
                sum(np.isin(b[:, i], t).astype(np.int64) for i, t in zip(idx, tg, strict=True)),
            )
        if isinstance(x, (MaxExpr, MinExpr)):
            fs = [self.expr(a) for a in x.args]
            agg = np.max if isinstance(x, MaxExpr) else np.min
            return lambda b: ("num", agg(np.stack([self._num(f, b) for f in fs], axis=1), axis=1))
        if isinstance(x, AddExpr):
            fs = [self.expr(a) for a in x.args]
            return lambda b: ("num", sum(self._num(f, b) for f in fs))
        if isinstance(x, SubExpr):
            lf, rf = self.expr(x.left), self.expr(x.right)
            return lambda b: ("num", self._num(lf, b) - self._num(rf, b))
        if isinstance(x, MulExpr):
            fs = [self.expr(a) for a in x.args]

            def mul(b: Batch) -> tuple[str, IntArray]:
                out = np.ones(len(b), dtype=np.int64)
                for f in fs:
                    out = out * self._num(f, b)
                return ("num", out)

            return mul
        if isinstance(x, AbsExpr):
            f = self.expr(x.arg)
            return lambda b: ("num", np.abs(self._num(f, b)))
        if isinstance(x, IndicatorExpr):
            p = self.event(x.event)
            return lambda b: ("num", p(b).astype(np.int64))
        raise NotVectorizable(f"{x.type} is not vectorised")  # pragma: no cover

    @staticmethod
    def _num(f: BFn, b: Batch) -> IntArray:
        kind, v = f(b)
        if kind != "num":
            raise NotVectorizable("arithmetic on text values")
        return v


class _VecSampler:
    def __init__(self, model: Model, rng: np.random.Generator, allowed: dict[int, frozenset[int]]):
        self.model = model
        self.rng = rng
        self.allowed = allowed
        for i in allowed:
            if model.vars[i].draw is not None:
                raise NotVectorizable("likelihood weighting on draws")

    def _choice(self, probs: FloatArray, size: int) -> IntArray:
        cum = np.cumsum(probs)
        cum /= cum[-1]
        idx: IntArray = np.searchsorted(cum, self.rng.random(size), side="right").astype(np.int64)
        return np.minimum(idx, len(probs) - 1)

    def sample(self, size: int) -> tuple[Batch, FloatArray]:
        model = self.model
        out = np.zeros((size, model.n), dtype=np.int64)
        w = np.ones(size)
        done: set[str] = set()
        for v in model.vars:
            if v.draw is not None:
                g = v.draw
                if g.name in done:
                    continue
                done.add(g.name)
                items = np.repeat(np.arange(len(g.counts)), g.counts)
                keys = self.rng.random((size, len(items)))
                picks = np.argsort(keys, axis=1)[:, : len(g.indices)]
                out[:, list(g.indices)] = items[picks]
                continue
            if v.probs is not None:
                table = np.array([[float(p) for p in v.probs]])
                rows = np.zeros(size, dtype=np.int64)
            else:
                assert v.cpt is not None
                parent_doms = [model.vars[p].domain for p in v.parents]
                combos = list(itertools.product(*parent_doms))
                table = np.array([[float(p) for p in v.cpt[c]] for c in combos])
                rows = np.zeros(size, dtype=np.int64)
                for p in v.parents:
                    rows = rows * len(model.vars[p].domain) + out[:, p]
            if v.index in self.allowed:
                mask = np.zeros(table.shape[1])
                mask[list(self.allowed[v.index])] = 1.0
                table = table * mask
                w *= table.sum(axis=1)[rows]
            col = np.zeros(size, dtype=np.int64)
            for r in np.unique(rows):
                sel = rows == r
                probs = table[r]
                if probs.sum() == 0:
                    continue
                col[sel] = self._choice(probs, int(sel.sum()))
            out[:, v.index] = col
        return out, w


def run_numpy(
    puzzle: PuzzleSpec,
    model: Model,
    allowed: dict[int, frozenset[int]],
    checks: list[EventNode],
    n_samples: int,
    seed: int | None,
    target_halfwidth: float | None,
    max_seconds: float | None,
    halfwidth: Callable[[int, dict[str, float]], float],
) -> dict[str, Any]:
    """Run the vectorised sampler and return the running sums the caller needs."""
    comp = _VecCompiler(model)
    preds = [comp.event(c) for c in checks]
    if isinstance(puzzle.query, VALUE_QUERY_TYPES):
        tf = comp.expr(puzzle.query.expr)

        def target(b: Batch) -> FloatArray:
            return _VecCompiler._num(tf, b).astype(np.float64)

    else:
        qp = comp.event(puzzle.query)

        def target(b: Batch) -> FloatArray:
            return qp(b).astype(np.float64)

    sampler = _VecSampler(model, np.random.default_rng(seed), allowed)
    # Fail fast (and fall back) before any real work if something is not vectorisable.
    probe, _ = sampler.sample(2)
    for p in preds:
        p(probe)
    target(probe)

    start = time.perf_counter()
    sums = dict.fromkeys(("sw", "sw2", "swt", "swt2", "s2t", "s2tt"), 0.0)
    trials = accepted = hits = 0
    stopped = False
    while trials < n_samples:
        size = min(BATCH, n_samples - trials)
        b, w = sampler.sample(size)
        trials += size
        keep = w > 0
        for p in preds:
            keep &= p(b)
        b, w = b[keep], w[keep]
        t = target(b)
        accepted += len(w)
        hits += int(np.count_nonzero(t))
        sums["sw"] += float(w.sum())
        sums["sw2"] += float((w * w).sum())
        sums["swt"] += float((w * t).sum())
        sums["swt2"] += float((w * t * t).sum())
        sums["s2t"] += float((w * w * t).sum())
        sums["s2tt"] += float((w * w * t * t).sum())
        if max_seconds is not None and time.perf_counter() - start > max_seconds:
            stopped = trials < n_samples
            break
        if (
            target_halfwidth is not None
            and accepted >= 1000
            and sums["sw"] > 0
            and halfwidth(accepted, sums) <= target_halfwidth
        ):
            stopped = trials < n_samples
            break
    return {"trials": trials, "accepted": accepted, "hits": hits, "stopped": stopped, **sums}
