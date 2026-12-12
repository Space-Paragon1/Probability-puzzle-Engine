"""Compiled probability model: variables in order, with exact conditional distributions.

:class:`Model` turns a :class:`~ppe.dsl.schema.PuzzleSpec` into a list of
:class:`CompiledVar` in an order where every variable comes after the variables it
depends on. Each variable's distribution, given the values of the variables before it,
is available exactly (as fractions) through :meth:`Model.distribution`, which the
enumerator and the Monte Carlo sampler share.

Values are parsed once: a variable whose domain is all integers holds ``int`` values,
any other variable holds ``str`` values.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from fractions import Fraction

from ppe.dsl.schema import DrawSpec, PuzzleSpec, VariableSpec, is_int_literal

Value = int | str
Assignment = tuple[Value, ...]


@dataclass(frozen=True)
class DrawGroup:
    """A block of draws without replacement."""

    name: str
    indices: tuple[int, ...]
    categories: tuple[str, ...]
    counts: tuple[int, ...]
    ordered: bool

    @property
    def population(self) -> int:
        return sum(self.counts)


@dataclass(frozen=True)
class CompiledVar:
    index: int
    name: str
    domain: tuple[str, ...]
    values: tuple[Value, ...]
    numeric: bool
    # Independent variables: fixed probabilities (aligned with ``values``).
    probs: tuple[Fraction, ...] | None = None
    # Dependent variables: parent indices and table keyed by parent raw values.
    parents: tuple[int, ...] = ()
    cpt: dict[tuple[str, ...], tuple[Fraction, ...]] | None = None
    # Draw membership.
    draw: DrawGroup | None = None
    draw_pos: int = 0
    weighted: bool = False

    @property
    def independent(self) -> bool:
        return self.probs is not None


@dataclass
class Model:
    spec: PuzzleSpec
    vars: list[CompiledVar] = field(default_factory=list)
    index: dict[str, int] = field(default_factory=dict)
    draws: list[DrawGroup] = field(default_factory=list)

    @classmethod
    def from_spec(cls, spec: PuzzleSpec) -> Model:
        m = cls(spec=spec)
        for v in spec.variables:
            m._add_variable(v)
        for d in spec.draws:
            m._add_draw(d)
        return m

    # construction -----------------------------------------------------------

    def _add_variable(self, v: VariableSpec) -> None:
        i = len(self.vars)
        numeric = all(is_int_literal(x) for x in v.domain)
        values: tuple[Value, ...] = (
            tuple(int(x) for x in v.domain) if numeric else tuple(v.domain)
        )
        if v.parents:
            cv = CompiledVar(
                index=i,
                name=v.name,
                domain=tuple(v.domain),
                values=values,
                numeric=numeric,
                parents=tuple(self.index[p] for p in v.parents),
                cpt={k: tuple(ps) for k, ps in v.conditional_probabilities().items()},
                weighted=True,
            )
        else:
            cv = CompiledVar(
                index=i,
                name=v.name,
                domain=tuple(v.domain),
                values=values,
                numeric=numeric,
                probs=tuple(v.probabilities()),
                weighted=v.is_weighted,
            )
        self.vars.append(cv)
        self.index[v.name] = i

    def _add_draw(self, d: DrawSpec) -> None:
        start = len(self.vars)
        cats = tuple(d.domain)
        counts = tuple(d.population[c] for c in cats)
        group = DrawGroup(
            name=d.name,
            indices=tuple(range(start, start + d.n)),
            categories=cats,
            counts=counts,
            ordered=d.ordered,
        )
        numeric = all(is_int_literal(x) for x in cats)
        values: tuple[Value, ...] = tuple(int(x) for x in cats) if numeric else cats
        for pos, name in enumerate(d.var_names):
            cv = CompiledVar(
                index=start + pos,
                name=name,
                domain=cats,
                values=values,
                numeric=numeric,
                draw=group,
                draw_pos=pos,
                weighted=True,
            )
            self.vars.append(cv)
            self.index[name] = start + pos
        self.draws.append(group)

    # queries ----------------------------------------------------------------

    @property
    def n(self) -> int:
        return len(self.vars)

    @property
    def weighted(self) -> bool:
        """True unless every state is equally likely (plain uniform variables)."""
        return any(v.weighted for v in self.vars)

    @property
    def independent(self) -> bool:
        return all(v.independent for v in self.vars)

    def distribution(self, i: int, prefix: Sequence[Value]) -> list[tuple[int, Fraction]]:
        """``[(value_index, probability)]`` of variable ``i`` given ``prefix`` = values of
        variables ``0..i-1``. Zero-probability values are left out."""
        v = self.vars[i]
        if v.probs is not None:
            return [(j, p) for j, p in enumerate(v.probs) if p]
        if v.cpt is not None:
            key = tuple(self._raw(k, prefix[k]) for k in v.parents)
            return [(j, p) for j, p in enumerate(v.cpt[key]) if p]
        g = v.draw
        assert g is not None
        used = [0] * len(g.categories)
        for k in g.indices[: v.draw_pos]:
            used[self.vars[k].values.index(prefix[k])] += 1
        remaining = g.population - v.draw_pos
        out = []
        for j, c in enumerate(g.counts):
            left = c - used[j]
            if left > 0:
                out.append((j, Fraction(left, remaining)))
        return out

    def _raw(self, k: int, value: Value) -> str:
        v = self.vars[k]
        return v.domain[v.values.index(value)]

    def raw_assignment(self, values: Sequence[Value]) -> dict[str, str]:
        """Assignment as ``{name: raw domain string}``."""
        return {v.name: v.domain[v.values.index(x)] for v, x in zip(self.vars, values, strict=True)}

    def state_space_size(self) -> int:
        size = 1
        for v in self.vars:
            size *= len(v.domain)
        return size
