"""Dynamic-programming solver over sufficient statistics (generating functions).

For independent variables, an event built from sums, counts, maxima, minima and single
variables depends on the state only through a few *statistics*. The solver folds the
variables in one at a time and keeps the exact probability of every combination of
statistic values seen so far, which is a convolution of the variables' generating
functions. The work grows with the number of distinct statistic values, not with the
size of the state space: the sum of 100 dice has 501 values, while 6^100 assignments
could never be enumerated.

Supported leaves: ``count_eq``, ``sum_eq``, ``max_cmp``, ``min_cmp``, ``value_eq``,
``in_set``, ``var_cmp`` and the expression leaves ``var``, ``sum``, ``count`` and
``max``/``min`` over variables, combined freely with arithmetic, comparisons, ``and``,
``or``, ``not`` and indicators. ``all_distinct``, ``increasing``, ``run`` and
``multiplicities`` are not, and neither are dependent variables or draws.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction

from ppe.core.evaluate import OPS, compare
from ppe.core.model import Model, Value
from ppe.core.result import TargetTable
from ppe.dsl.schema import (
    VALUE_QUERY_TYPES,
    AbsExpr,
    AddExpr,
    AndEvent,
    Compare,
    ConstExpr,
    CountConstraint,
    CountExpr,
    EventNode,
    ExprNode,
    IndicatorExpr,
    InSet,
    MaxCompare,
    MaxExpr,
    MinCompare,
    MinExpr,
    MulExpr,
    NotEvent,
    OrEvent,
    PuzzleSpec,
    SubExpr,
    SumConstraint,
    SumExpr,
    ValueConstraint,
    VarCompare,
    VarExpr,
)

Stats = tuple[Value | None, ...]
SPred = Callable[[Stats], bool]
SFn = Callable[[Stats], Value]


class NotDPable(Exception):
    """The puzzle uses something the DP solver cannot fold."""


@dataclass(frozen=True)
class Stat:
    kind: str  # "sum" | "count" | "max" | "min" | "var"
    indices: tuple[int, ...]
    targets: frozenset[Value] = frozenset()


class _StatCompiler:
    def __init__(self, model: Model) -> None:
        self.model = model
        self.stats: list[Stat] = []
        self._pos: dict[Stat, int] = {}

    def _stat(self, s: Stat) -> int:
        if s not in self._pos:
            self._pos[s] = len(self.stats)
            self.stats.append(s)
        return self._pos[s]

    def _idx(self, names: list[str]) -> tuple[int, ...]:
        return tuple(sorted(self.model.index[n] for n in names))

    def _targets(self, names: list[str], raws: list[str]) -> frozenset[Value]:
        out: set[Value] = set()
        for n in names:
            v = self.model.vars[self.model.index[n]]
            out.update(v.values[v.domain.index(r)] for r in raws if r in v.domain)
        return frozenset(out)

    def _var(self, name: str) -> int:
        return self._stat(Stat("var", (self.model.index[name],)))

    def event(self, e: EventNode) -> SPred:  # noqa: PLR0911
        if isinstance(e, CountConstraint):
            k = self._stat(Stat("count", self._idx(e.vars), self._targets(e.vars, e.values)))
            op, c = OPS[e.op], e.k
            return lambda s: op(s[k], c)
        if isinstance(e, (SumConstraint, MaxCompare, MinCompare)):
            kind = {SumConstraint: "sum", MaxCompare: "max", MinCompare: "min"}[type(e)]
            k = self._stat(Stat(kind, self._idx(e.vars)))
            op, c = OPS[e.op], e.k
            return lambda s: op(s[k], c)
        if isinstance(e, ValueConstraint):
            k = self._var(e.var)
            v = self.model.vars[self.model.index[e.var]]
            target = v.values[v.domain.index(e.value)]
            return lambda s: s[k] == target
        if isinstance(e, InSet):
            k = self._var(e.var)
            ts = self._targets([e.var], e.values)
            return lambda s: s[k] in ts
        if isinstance(e, VarCompare):
            i, j = self._var(e.left), self._var(e.right)
            op_name = e.op
            return lambda s: compare(s[i], op_name, s[j])
        if isinstance(e, Compare):
            lf, rf = self.expr(e.left), self.expr(e.right)
            op_name = e.op
            return lambda s: compare(lf(s), op_name, rf(s))
        if isinstance(e, AndEvent):
            ps = [self.event(a) for a in e.args]
            return lambda s: all(p(s) for p in ps)
        if isinstance(e, OrEvent):
            ps = [self.event(a) for a in e.args]
            return lambda s: any(p(s) for p in ps)
        if isinstance(e, NotEvent):
            p = self.event(e.arg)
            return lambda s: not p(s)
        raise NotDPable(f"{e.type} is not supported by the DP solver")

    def expr(self, x: ExprNode) -> SFn:  # noqa: PLR0911
        if isinstance(x, ConstExpr):
            c = x.value
            return lambda s: c
        if isinstance(x, VarExpr):
            k = self._var(x.name)
            return lambda s: s[k]  # type: ignore[return-value]
        if isinstance(x, SumExpr):
            k = self._stat(Stat("sum", self._idx(x.vars)))
            return lambda s: s[k]  # type: ignore[return-value]
        if isinstance(x, CountExpr):
            k = self._stat(Stat("count", self._idx(x.vars), self._targets(x.vars, x.values)))
            return lambda s: s[k]  # type: ignore[return-value]
        if isinstance(x, (MaxExpr, MinExpr)):
            kind = "max" if isinstance(x, MaxExpr) else "min"
            agg = max if kind == "max" else min
            if all(isinstance(a, VarExpr) for a in x.args):
                names = [a.name for a in x.args if isinstance(a, VarExpr)]
                k = self._stat(Stat(kind, self._idx(names)))
                return lambda s: s[k]  # type: ignore[return-value]
            fs = [self.expr(a) for a in x.args]
            return lambda s: agg(f(s) for f in fs)  # type: ignore[type-var]
        if isinstance(x, AddExpr):
            fs = [self.expr(a) for a in x.args]
            return lambda s: sum(f(s) for f in fs)  # type: ignore[misc]
        if isinstance(x, SubExpr):
            lf, rf = self.expr(x.left), self.expr(x.right)
            return lambda s: lf(s) - rf(s)  # type: ignore[operator]
        if isinstance(x, MulExpr):
            fs = [self.expr(a) for a in x.args]
            return lambda s: math.prod(f(s) for f in fs)  # type: ignore[misc]
        if isinstance(x, AbsExpr):
            f = self.expr(x.arg)
            return lambda s: abs(f(s))  # type: ignore[arg-type]
        if isinstance(x, IndicatorExpr):
            p = self.event(x.event)
            return lambda s: 1 if p(s) else 0
        raise NotDPable(f"{x.type} is not supported by the DP solver")  # pragma: no cover


@dataclass
class DPPlan:
    model: Model
    stats: list[Stat]
    given: SPred
    target: SFn

    def estimated_states(self) -> int:
        """Upper bound on the number of distinct statistic tuples."""
        size = 1
        for s in self.stats:
            vs = [self.model.vars[i] for i in s.indices]
            if s.kind == "sum":
                lo = sum(min(v.values) for v in vs)  # type: ignore[type-var,misc]
                hi = sum(max(v.values) for v in vs)  # type: ignore[type-var,misc]
                size *= hi - lo + 1
            elif s.kind == "count":
                size *= len(vs) + 1
            elif s.kind in ("max", "min"):
                size *= len({x for v in vs for x in v.values})
            else:
                size *= len(vs[0].values)
        return size

    def estimated_cost(self) -> int:
        touched = {i for s in self.stats for i in s.indices}
        work = sum(len(self.model.vars[i].values) for i in touched)
        return self.estimated_states() * max(1, work)


def plan_dp(model: Model, spec: PuzzleSpec) -> DPPlan:
    """Build a DP plan, or raise :class:`NotDPable`."""
    if not model.independent:
        raise NotDPable("the DP solver needs independent variables (no draws or cpt)")
    comp = _StatCompiler(model)
    preds = [comp.event(c) for c in spec.constraints]

    def given(s: Stats) -> bool:
        return all(p(s) for p in preds)

    q = spec.query
    if isinstance(q, VALUE_QUERY_TYPES):
        target = comp.expr(q.expr)
    else:
        qp = comp.event(q)

        def target(s: Stats) -> Value:
            return 1 if qp(s) else 0

    return DPPlan(model=model, stats=comp.stats, given=given, target=target)


def dp_table(plan: DPPlan) -> TargetTable:
    """Fold the variables and return the exact :class:`TargetTable`."""
    model, stats = plan.model, plan.stats
    by_var: dict[int, list[int]] = defaultdict(list)
    for k, s in enumerate(stats):
        for i in s.indices:
            by_var[i].append(k)

    init: Stats = tuple(0 if s.kind in ("sum", "count") else None for s in stats)
    # state -> [integer mass, number of assignments]
    table: dict[Stats, list[int]] = {init: [1, 1]}
    den = 1
    untouched_states = 1
    for v in model.vars:
        assert v.probs is not None
        positive = [(x, p) for x, p in zip(v.values, v.probs, strict=True) if p]
        if v.index not in by_var:
            untouched_states *= len(positive)
            continue
        d = math.lcm(*(p.denominator for _, p in positive))
        den *= d
        options = [(x, int(p * d)) for x, p in positive]
        ks = by_var[v.index]
        new: dict[Stats, list[int]] = defaultdict(lambda: [0, 0])
        for state, (mass, cnt) in table.items():
            for x, w in options:
                s = list(state)
                for k in ks:
                    st = stats[k]
                    cur = s[k]
                    if st.kind == "sum":
                        s[k] = cur + x  # type: ignore[operator]
                    elif st.kind == "count":
                        s[k] = cur + (x in st.targets)  # type: ignore[operator]
                    elif st.kind == "max":
                        s[k] = x if cur is None or x > cur else cur  # type: ignore[operator]
                    elif st.kind == "min":
                        s[k] = x if cur is None or x < cur else cur  # type: ignore[operator]
                    else:
                        s[k] = x
                acc = new[tuple(s)]
                acc[0] += mass * w
                acc[1] += cnt
        table = new

    by_value: dict[Value, int] = defaultdict(int)
    total = given_n = hit_n = 0
    given_mass = 0
    for state, (mass, cnt) in table.items():
        total += cnt
        if not plan.given(state):
            continue
        given_n += cnt
        given_mass += mass
        t = plan.target(state)
        by_value[t] += mass
        if t:
            hit_n += cnt
    mult = untouched_states
    return TargetTable(
        mass_given=Fraction(given_mass, den),
        by_value={v: Fraction(m, den) for v, m in by_value.items()},
        counts={"total": total * mult, "given": given_n * mult, "hit": hit_n * mult},
        notes=[f"Folded {len(stats)} statistic(s) over {len(table):,} distinct values."],
    )
