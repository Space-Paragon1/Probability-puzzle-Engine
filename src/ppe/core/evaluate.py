"""Compile DSL events and expressions into fast Python closures.

A compiled event is a function ``Assignment -> bool`` and a compiled expression is a
function ``Assignment -> int | str``, where an assignment is the tuple of parsed values
of every variable in :class:`~ppe.core.model.Model` order.
"""

from __future__ import annotations

import operator
from collections import Counter
from collections.abc import Callable, Sequence
from fractions import Fraction

from ppe.core.model import Assignment, Model, Value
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
    IndicatorExpr,
    Increasing,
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

Pred = Callable[[Assignment], bool]
Fn = Callable[[Assignment], Value]
Number = int | Fraction

OPS: dict[str, Callable[[object, object], bool]] = {
    "==": operator.eq,
    "!=": operator.ne,
    ">=": operator.ge,  # type: ignore[dict-item]
    "<=": operator.le,  # type: ignore[dict-item]
    ">": operator.gt,  # type: ignore[dict-item]
    "<": operator.lt,  # type: ignore[dict-item]
}


def compare(x: object, op: str, y: object) -> bool:
    """Compare two values. Mixed int/str values compare by their text for ``==``/``!=``."""
    if isinstance(x, str) != isinstance(y, str):
        x, y = str(x), str(y)
    return OPS[op](x, y)


class Compiler:
    """Compiles events and expressions against one :class:`Model`."""

    def __init__(self, model: Model) -> None:
        self.model = model

    def _idx(self, names: Sequence[str]) -> tuple[int, ...]:
        return tuple(self.model.index[n] for n in names)

    def _val(self, name: str, raw: str) -> Value:
        v = self.model.vars[self.model.index[name]]
        return v.values[v.domain.index(raw)]

    # events -------------------------------------------------------------------

    def event(self, e: EventNode) -> Pred:  # noqa: PLR0911, PLR0912
        if isinstance(e, CountConstraint):
            idx = self._idx(e.vars)
            targets = {
                self._val(n, raw)
                for n in e.vars
                for raw in e.values
                if raw in self.model.vars[self.model.index[n]].domain
            }
            op, k = OPS[e.op], e.k
            return lambda a: op(sum(1 for i in idx if a[i] in targets), k)
        if isinstance(e, ValueConstraint):
            i = self.model.index[e.var]
            target = self._val(e.var, e.value)
            return lambda a: a[i] == target
        if isinstance(e, InSet):
            i = self.model.index[e.var]
            targets = frozenset(self._val(e.var, raw) for raw in e.values)
            return lambda a: a[i] in targets
        if isinstance(e, SumConstraint):
            idx = self._idx(e.vars)
            op, k = OPS[e.op], e.k
            return lambda a: op(sum(a[i] for i in idx), k)  # type: ignore[misc]
        if isinstance(e, MaxCompare):
            idx = self._idx(e.vars)
            op, k = OPS[e.op], e.k
            return lambda a: op(max(a[i] for i in idx), k)  # type: ignore[type-var]
        if isinstance(e, MinCompare):
            idx = self._idx(e.vars)
            op, k = OPS[e.op], e.k
            return lambda a: op(min(a[i] for i in idx), k)  # type: ignore[type-var]
        if isinstance(e, VarCompare):
            i, j = self.model.index[e.left], self.model.index[e.right]
            op_name = e.op
            return lambda a: compare(a[i], op_name, a[j])
        if isinstance(e, AllDistinct):
            idx = self._idx(e.vars)
            n = len(idx)
            return lambda a: len({a[i] for i in idx}) == n
        if isinstance(e, Increasing):
            idx = self._idx(e.vars)
            cmp = operator.lt if e.strict else operator.le
            pairs = list(zip(idx, idx[1:], strict=False))
            return lambda a: all(cmp(a[i], a[j]) for i, j in pairs)  # type: ignore[operator]
        if isinstance(e, Run):
            return self._run(e)
        if isinstance(e, Multiplicities):
            idx = self._idx(e.vars)
            pattern = tuple(sorted(e.pattern, reverse=True))
            return lambda a: tuple(sorted(Counter(a[i] for i in idx).values(), reverse=True)) == (
                pattern
            )
        if isinstance(e, Compare):
            left, right = self.expr(e.left), self.expr(e.right)
            op_name = e.op
            return lambda a: compare(left(a), op_name, right(a))
        if isinstance(e, AndEvent):
            preds = [self.event(x) for x in e.args]
            return lambda a: all(p(a) for p in preds)
        if isinstance(e, OrEvent):
            preds = [self.event(x) for x in e.args]
            return lambda a: any(p(a) for p in preds)
        if isinstance(e, NotEvent):
            p = self.event(e.arg)
            return lambda a: not p(a)
        raise TypeError(f"unsupported event {type(e).__name__}")  # pragma: no cover

    def _run(self, e: Run) -> Pred:
        idx = self._idx(e.vars)
        length = e.length
        allowed: frozenset[Value] | None = None
        if e.values is not None:
            allowed = frozenset(
                self._val(n, raw)
                for n in e.vars
                for raw in e.values
                if raw in self.model.vars[self.model.index[n]].domain
            )

        def pred(a: Assignment) -> bool:
            streak, prev = 0, None
            for i in idx:
                x = a[i]
                if allowed is not None and x not in allowed:
                    streak, prev = 0, None
                    continue
                streak = streak + 1 if (streak and x == prev) else 1
                prev = x
                if streak >= length:
                    return True
            return False

        return pred

    # expressions ----------------------------------------------------------------

    def expr(self, x: ExprNode) -> Fn:  # noqa: PLR0911
        if isinstance(x, ConstExpr):
            c = x.value
            return lambda a: c
        if isinstance(x, VarExpr):
            i = self.model.index[x.name]
            return lambda a: a[i]
        if isinstance(x, SumExpr):
            idx = self._idx(x.vars)
            return lambda a: sum(a[i] for i in idx)  # type: ignore[misc]
        if isinstance(x, CountExpr):
            idx = self._idx(x.vars)
            targets = {
                self._val(n, raw)
                for n in x.vars
                for raw in x.values
                if raw in self.model.vars[self.model.index[n]].domain
            }
            return lambda a: sum(1 for i in idx if a[i] in targets)
        if isinstance(x, MaxExpr):
            fs = [self.expr(y) for y in x.args]
            return lambda a: max(f(a) for f in fs)  # type: ignore[type-var]
        if isinstance(x, MinExpr):
            fs = [self.expr(y) for y in x.args]
            return lambda a: min(f(a) for f in fs)  # type: ignore[type-var]
        if isinstance(x, AddExpr):
            fs = [self.expr(y) for y in x.args]
            return lambda a: sum(f(a) for f in fs)  # type: ignore[misc]
        if isinstance(x, SubExpr):
            lf, rf = self.expr(x.left), self.expr(x.right)
            return lambda a: lf(a) - rf(a)  # type: ignore[operator]
        if isinstance(x, MulExpr):
            fs = [self.expr(y) for y in x.args]

            def mul(a: Assignment) -> Value:
                out = 1
                for f in fs:
                    out *= f(a)  # type: ignore[assignment,operator]
                return out

            return mul
        if isinstance(x, AbsExpr):
            f = self.expr(x.arg)
            return lambda a: abs(f(a))  # type: ignore[arg-type]
        if isinstance(x, IndicatorExpr):
            p = self.event(x.event)
            return lambda a: 1 if p(a) else 0
        raise TypeError(f"unsupported expression {type(x).__name__}")  # pragma: no cover


def compile_given(model: Model, spec: PuzzleSpec) -> Pred:
    """The conjunction of all constraints."""
    comp = Compiler(model)
    preds = [comp.event(c) for c in spec.constraints]
    if not preds:
        return lambda a: True
    if len(preds) == 1:
        return preds[0]
    return lambda a: all(p(a) for p in preds)


def compile_target(model: Model, spec: PuzzleSpec) -> Fn:
    """The value the query looks at: 1/0 for an event, the expression otherwise."""
    comp = Compiler(model)
    q = spec.query
    if isinstance(q, VALUE_QUERY_TYPES):
        return comp.expr(q.expr)
    p = comp.event(q)
    return lambda a: 1 if p(a) else 0
