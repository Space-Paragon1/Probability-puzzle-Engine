"""Symmetry reduction: enumerate multiset counts instead of every assignment.

Variables are *exchangeable* when swapping their values changes neither their joint
distribution nor the truth of any event in the puzzle. Independent variables with the
same domain and weights qualify, and so do the draws of one draw block. When every
event looks at such a class symmetrically (through counts, sums, maxima and so on),
the solver enumerates how many members take each value, a composition of the class
size, and weighs each composition by its multinomial (or multivariate hypergeometric)
probability. ``n`` fair dice need C(n+5, 5) compositions instead of 6^n assignments.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from fractions import Fraction

from ppe.core.evaluate import Fn, Pred
from ppe.core.model import Model, Value
from ppe.core.result import TargetTable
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
    MaxCompare,
    MaxExpr,
    MinCompare,
    MinExpr,
    MulExpr,
    Multiplicities,
    NotEvent,
    OrEvent,
    PuzzleSpec,
    SubExpr,
    SumConstraint,
    SumExpr,
    VarExpr,
)

# (variable names referenced, whether the reference is symmetric in them)
Ref = tuple[frozenset[str], bool]


def collect_refs(spec: PuzzleSpec) -> list[Ref]:
    """Every leaf reference to variables in the constraints and the query."""
    refs: list[Ref] = []
    for c in spec.constraints:
        _event_refs(c, refs)
    q = spec.query
    if isinstance(q, VALUE_QUERY_TYPES):
        _expr_refs(q.expr, refs)
    else:
        _event_refs(q, refs)
    return refs


def _event_refs(e: EventNode, out: list[Ref]) -> None:  # noqa: PLR0911
    if isinstance(
        e, (CountConstraint, SumConstraint, MaxCompare, MinCompare, AllDistinct, Multiplicities)
    ):
        out.append((frozenset(e.vars), True))
        return
    if isinstance(e, (AndEvent, OrEvent)):
        for a in e.args:
            _event_refs(a, out)
        return
    if isinstance(e, NotEvent):
        _event_refs(e.arg, out)
        return
    if isinstance(e, Compare):
        _expr_refs(e.left, out)
        _expr_refs(e.right, out)
        return
    # value_eq, in_set, var_cmp, increasing, run: position-sensitive.
    names: set[str] = set()
    for attr in ("var", "left", "right"):
        val = getattr(e, attr, None)
        if isinstance(val, str):
            names.add(val)
    names.update(getattr(e, "vars", []) or [])
    out.append((frozenset(names), False))


def _expr_refs(x: ExprNode, out: list[Ref]) -> None:
    if isinstance(x, ConstExpr):
        return
    if isinstance(x, VarExpr):
        out.append((frozenset([x.name]), False))
    elif isinstance(x, (SumExpr, CountExpr)):
        out.append((frozenset(x.vars), True))
    elif isinstance(x, (MaxExpr, MinExpr)) and all(isinstance(a, VarExpr) for a in x.args):
        out.append((frozenset(a.name for a in x.args if isinstance(a, VarExpr)), True))
    elif isinstance(x, (MaxExpr, MinExpr, AddExpr, MulExpr)):
        for a in x.args:
            _expr_refs(a, out)
    elif isinstance(x, SubExpr):
        _expr_refs(x.left, out)
        _expr_refs(x.right, out)
    elif isinstance(x, AbsExpr):
        _expr_refs(x.arg, out)
    elif isinstance(x, IndicatorExpr):
        _event_refs(x.event, out)


@dataclass(frozen=True)
class Unit:
    """A variable, or a class of exchangeable variables enumerated by counts."""

    indices: tuple[int, ...]
    draw: bool = False

    @property
    def size(self) -> int:
        return len(self.indices)


def exchangeable_units(model: Model, spec: PuzzleSpec) -> list[Unit]:
    """Partition the variables into exchangeable classes (partition refinement)."""
    parents = {p for v in model.vars for p in v.parents}
    # Initial classes: identical independent distributions, or a whole draw block.
    classes: dict[object, list[int]] = defaultdict(list)
    for v in model.vars:
        if v.index in parents or v.cpt is not None:
            key: object = ("single", v.index)
        elif v.draw is not None:
            key = ("draw", v.draw.name)
        else:
            key = ("iid", v.domain, v.probs)
        classes[key].append(v.index)
    parts: list[tuple[list[int], bool]] = [
        (idx, isinstance(k, tuple) and k[0] == "draw") for k, idx in classes.items()
    ]
    for names, symmetric in collect_refs(spec):
        refs = {model.index[n] for n in names}
        new_parts: list[tuple[list[int], bool]] = []
        for idx, is_draw in parts:
            inside = [i for i in idx if i in refs]
            if not inside:
                new_parts.append((idx, is_draw))
                continue
            outside = [i for i in idx if i not in refs]
            if is_draw:
                # Draws are only exchangeable as a whole block.
                if symmetric and not outside:
                    new_parts.append((idx, True))
                else:
                    new_parts.extend(([i], True) for i in idx)
            elif symmetric:
                new_parts.append((inside, False))
                if outside:
                    new_parts.append((outside, False))
            else:
                new_parts.extend(([i], False) for i in inside)
                if outside:
                    new_parts.append((outside, False))
        parts = new_parts
    units = [Unit(tuple(sorted(idx)), draw=is_draw and len(idx) > 1) for idx, is_draw in parts]
    units.sort(key=lambda u: u.indices[0])
    return units


def _compositions(n: int, caps: Sequence[int]) -> Iterator[tuple[int, ...]]:
    """All ``c`` with ``sum(c) == n`` and ``0 <= c[j] <= caps[j]``."""
    k = len(caps)
    suffix = [0] * (k + 1)
    for j in range(k - 1, -1, -1):
        suffix[j] = suffix[j + 1] + caps[j]
    cur = [0] * k

    def rec(j: int, left: int) -> Iterator[tuple[int, ...]]:
        if j == k - 1:
            if left <= caps[j]:
                cur[j] = left
                yield tuple(cur)
            return
        lo = max(0, left - suffix[j + 1])
        for c in range(min(left, caps[j]), lo - 1, -1):
            cur[j] = c
            yield from rec(j + 1, left - c)

    if n <= suffix[0]:
        yield from rec(0, n)


def reduced_size(model: Model, units: list[Unit]) -> int:
    """Number of reduced states the symmetric enumerator visits (an upper bound)."""
    size = 1
    for u in units:
        v = model.vars[u.indices[0]]
        k = len(v.domain)
        if u.size == 1:
            size *= k
        else:
            size *= math.comb(u.size + k - 1, k - 1)
    return size


def symmetric_table(
    model: Model,
    units: list[Unit],
    given: Pred,
    target: Fn,
    *,
    trace: bool = False,
    max_trace: int = 50,
) -> TargetTable:
    """Exact :class:`TargetTable` over the reduced state space."""
    by_value: dict[Value, Fraction] = defaultdict(Fraction)
    counts = {"total": 0, "given": 0, "hit": 0}
    given_mass = Fraction(0)
    cur: list[Value] = [0] * model.n
    given_states: list[dict[str, str]] = []
    hit_states: list[dict[str, str]] = []

    def visit(w: Fraction, mult: int) -> None:
        nonlocal given_mass
        a = tuple(cur)
        counts["total"] += mult
        if not given(a):
            return
        counts["given"] += mult
        given_mass += w
        t = target(a)
        by_value[t] += w
        if t:
            counts["hit"] += mult
        if trace:
            if len(given_states) < max_trace:
                given_states.append(model.raw_assignment(a))
            if t and len(hit_states) < max_trace:
                hit_states.append(model.raw_assignment(a))

    def rec(u_i: int, w: Fraction, mult: int) -> None:
        if u_i == len(units):
            visit(w, mult)
            return
        u = units[u_i]
        first = model.vars[u.indices[0]]
        if u.size == 1:
            for j, p in model.distribution(first.index, cur):
                cur[first.index] = first.values[j]
                rec(u_i + 1, w * p, mult)
            return
        n = u.size
        if u.draw:
            g = first.draw
            assert g is not None
            caps: Sequence[int] = g.counts
            denom = math.comb(g.population, n)
        else:
            assert first.probs is not None
            caps = [n if p else 0 for p in first.probs]
        for comp in _compositions(n, caps):
            multinom = math.factorial(n)
            for c in comp:
                multinom //= math.factorial(c)
            if u.draw:
                ways = 1
                for c, cap in zip(comp, caps, strict=True):
                    ways *= math.comb(cap, c)
                p_comp = Fraction(ways, denom)
            else:
                assert first.probs is not None
                p_comp = Fraction(multinom)
                for c, p in zip(comp, first.probs, strict=True):
                    if c:
                        p_comp *= p**c
            pos = 0
            for j, c in enumerate(comp):
                for _ in range(c):
                    cur[u.indices[pos]] = first.values[j]
                    pos += 1
            rec(u_i + 1, w * p_comp, mult * multinom)

    rec(0, Fraction(1), 1)
    notes = []
    if trace:
        notes.append("States are listed once per multiset (one representative ordering).")
    return TargetTable(
        mass_given=given_mass,
        by_value=dict(by_value),
        counts=counts,
        given_states=given_states if trace else None,
        hit_states=hit_states if trace else None,
        notes=notes,
    )
