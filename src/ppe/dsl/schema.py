"""The puzzle DSL: Pydantic models for variables, events, expressions and queries.

A puzzle is a finite set of discrete random variables, a list of constraints (the
condition, read as a conjunction) and a query. The JSON form of these models is the
canonical form of a puzzle; the text syntax in :mod:`ppe.dsl.parser` compiles to it.

Schema version 1 covers:

* variables with uniform, weighted (``"1/3"``, ``0.25``, ``3``) or conditional weights
  (``parents`` + ``cpt``, a small Bayesian network);
* draws without replacement from a multiset population (cards, urns);
* events: ``count_eq``, ``value_eq``, ``sum_eq``, ``var_cmp``, ``in_set``,
  ``all_distinct``, ``max_cmp``, ``min_cmp``, ``increasing``, ``run``,
  ``multiplicities``, ``compare`` and the boolean ``and``, ``or``, ``not``;
* queries: an event (probability), or ``expectation``, ``variance`` or
  ``distribution`` of a numeric expression.

Semantic checks (unknown variables, values outside a domain, sums over non-numeric
domains, ...) run in :meth:`PuzzleSpec.validate_semantics` and raise ``ValueError`` with
a message that starts with the path of the offending field.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterator, Sequence
from fractions import Fraction
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, StrictFloat, StrictInt, model_validator

SCHEMA_VERSION = 1

Op = Literal["==", "!=", ">=", "<=", ">", "<"]
ORDER_OPS = frozenset({">=", "<=", ">", "<"})

# A weight may be an int, a float or a string such as "1/3" or "0.25".
Weight = Union[StrictInt, StrictFloat, str]


def parse_weight(w: int | float | str) -> Fraction:
    """Parse one weight into an exact :class:`~fractions.Fraction`.

    Floats are read through their shortest decimal representation, so ``0.1`` is
    exactly ``1/10`` and not the nearest binary double.
    """
    try:
        value = Fraction(w) if isinstance(w, int) else Fraction(str(w).strip())
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError(f"invalid weight {w!r}: use a number or a fraction like '1/3'") from exc
    return value


def is_int_literal(s: str) -> bool:
    """True if ``s`` is an integer literal such as ``"6"`` or ``"-2"``."""
    try:
        int(s)
    except ValueError:
        return False
    return True


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=False)


# ── Variables and draws ──────────────────────────────────────────────────────


class VariableSpec(_Model):
    """One discrete random variable.

    ``weights`` are unnormalised and default to uniform. A variable with ``parents``
    takes its weights from ``cpt`` instead: one weight list per combination of parent
    values, keyed by the parent values joined with commas (``"H"``, ``"1,T"``).
    """

    name: str = Field(min_length=1, max_length=64)
    domain: list[str] = Field(min_length=1)
    weights: list[Weight] | None = None
    parents: list[str] | None = None
    cpt: dict[str, list[Weight]] | None = None

    @model_validator(mode="after")
    def _check_weights(self) -> VariableSpec:
        if len(set(self.domain)) != len(self.domain):
            raise ValueError(f"domain of {self.name!r} has duplicate values")
        if any(v == "" for v in self.domain):
            raise ValueError(f"domain of {self.name!r} has an empty value")
        if self.weights is not None:
            if self.parents:
                raise ValueError(f"{self.name!r}: give either weights or parents+cpt, not both")
            _check_weight_list(self.weights, len(self.domain), f"weights of {self.name!r}")
        if self.parents is not None and self.cpt is None:
            raise ValueError(f"{self.name!r}: parents need a cpt")
        if self.cpt is not None:
            if not self.parents:
                raise ValueError(f"{self.name!r}: cpt needs parents")
            for key, ws in self.cpt.items():
                _check_weight_list(ws, len(self.domain), f"cpt[{key!r}] of {self.name!r}")
        return self

    def probabilities(self) -> list[Fraction]:
        """Normalised marginal weights of an independent variable, as fractions."""
        if self.weights is None:
            n = len(self.domain)
            return [Fraction(1, n)] * n
        return _normalise(self.weights)

    def conditional_probabilities(self) -> dict[tuple[str, ...], list[Fraction]]:
        """Normalised conditional table, keyed by a tuple of parent values."""
        assert self.cpt is not None
        return {tuple(k.split(",")): _normalise(v) for k, v in self.cpt.items()}

    @property
    def is_weighted(self) -> bool:
        if self.cpt is not None:
            return True
        if self.weights is None:
            return False
        ps = self.probabilities()
        return any(p != ps[0] for p in ps)


def _check_weight_list(ws: Sequence[Weight], n: int, what: str) -> None:
    if len(ws) != n:
        raise ValueError(f"{what} must have the same length as the domain ({n})")
    parsed = [parse_weight(w) for w in ws]
    if any(w < 0 for w in parsed):
        raise ValueError(f"{what} must be non-negative")
    if sum(parsed) == 0:
        raise ValueError(f"{what} must not all be zero")


def _normalise(ws: Sequence[Weight]) -> list[Fraction]:
    parsed = [parse_weight(w) for w in ws]
    total = sum(parsed, Fraction(0))
    return [w / total for w in parsed]


class DrawSpec(_Model):
    """``n`` draws without replacement from a multiset ``population``.

    The draws become variables ``{name}1`` ... ``{name}n`` whose domain is the list of
    categories. With ``ordered: false`` the positions carry no meaning: every event
    that looks at the draws must look at all of them, symmetrically (counts, sums,
    maxima, ``all_distinct``, ``multiplicities``).
    """

    name: str = Field(min_length=1, max_length=48)
    population: dict[str, int] = Field(min_length=1)
    n: int = Field(ge=1, le=64)
    ordered: bool = True

    @model_validator(mode="after")
    def _check_population(self) -> DrawSpec:
        if any(c < 0 for c in self.population.values()):
            raise ValueError(f"draw {self.name!r}: population counts must be non-negative")
        if any(k == "" for k in self.population):
            raise ValueError(f"draw {self.name!r}: category names must be non-empty")
        total = sum(self.population.values())
        if self.n > total:
            raise ValueError(f"draw {self.name!r}: cannot draw {self.n} from {total} items")
        return self

    @property
    def var_names(self) -> list[str]:
        return [f"{self.name}{i}" for i in range(1, self.n + 1)]

    @property
    def domain(self) -> list[str]:
        return [k for k, c in self.population.items() if c > 0]


# ── Expressions ──────────────────────────────────────────────────────────────


class ConstExpr(_Model):
    type: Literal["const"] = "const"
    value: StrictInt | str


class VarExpr(_Model):
    type: Literal["var"] = "var"
    name: str


class SumExpr(_Model):
    type: Literal["sum"] = "sum"
    vars: list[str] = Field(min_length=1)


class CountExpr(_Model):
    type: Literal["count"] = "count"
    vars: list[str] = Field(min_length=1)
    values: list[str] = Field(min_length=1)


class MaxExpr(_Model):
    type: Literal["max"] = "max"
    args: list[Expr] = Field(min_length=1)


class MinExpr(_Model):
    type: Literal["min"] = "min"
    args: list[Expr] = Field(min_length=1)


class AddExpr(_Model):
    type: Literal["add"] = "add"
    args: list[Expr] = Field(min_length=1)


class SubExpr(_Model):
    type: Literal["sub"] = "sub"
    left: Expr
    right: Expr


class MulExpr(_Model):
    type: Literal["mul"] = "mul"
    args: list[Expr] = Field(min_length=1)


class AbsExpr(_Model):
    type: Literal["abs"] = "abs"
    arg: Expr


class IndicatorExpr(_Model):
    """1 if ``event`` holds, else 0. ``E[indicator]`` is a probability."""

    type: Literal["indicator"] = "indicator"
    event: Event


Expr = Annotated[
    Union[
        ConstExpr,
        VarExpr,
        SumExpr,
        CountExpr,
        MaxExpr,
        MinExpr,
        AddExpr,
        SubExpr,
        MulExpr,
        AbsExpr,
        IndicatorExpr,
    ],
    Field(discriminator="type"),
]


# ── Events ───────────────────────────────────────────────────────────────────


class CountConstraint(_Model):
    """How many of ``vars`` take a value in ``values``, compared with ``k``."""

    type: Literal["count_eq"] = "count_eq"
    values: list[str] = Field(min_length=1)
    vars: list[str] = Field(min_length=1)
    op: Op
    k: int


class ValueConstraint(_Model):
    """A single variable equals ``value``."""

    type: Literal["value_eq"] = "value_eq"
    var: str
    value: str


class SumConstraint(_Model):
    """The sum of integer-valued ``vars``, compared with ``k``."""

    type: Literal["sum_eq"] = "sum_eq"
    vars: list[str] = Field(min_length=1)
    op: Op
    k: int


class VarCompare(_Model):
    """Two variables compared with each other, e.g. ``d1 > d2``."""

    type: Literal["var_cmp"] = "var_cmp"
    left: str
    op: Op
    right: str


class InSet(_Model):
    """A variable takes one of ``values``."""

    type: Literal["in_set"] = "in_set"
    var: str
    values: list[str] = Field(min_length=1)


class AllDistinct(_Model):
    """No two of ``vars`` are equal."""

    type: Literal["all_distinct"] = "all_distinct"
    vars: list[str] = Field(min_length=2)


class MaxCompare(_Model):
    """The largest of integer-valued ``vars``, compared with ``k``."""

    type: Literal["max_cmp"] = "max_cmp"
    vars: list[str] = Field(min_length=1)
    op: Op
    k: int


class MinCompare(_Model):
    """The smallest of integer-valued ``vars``, compared with ``k``."""

    type: Literal["min_cmp"] = "min_cmp"
    vars: list[str] = Field(min_length=1)
    op: Op
    k: int


class Increasing(_Model):
    """``vars`` are in increasing order (strictly by default)."""

    type: Literal["increasing"] = "increasing"
    vars: list[str] = Field(min_length=2)
    strict: bool = True


class Run(_Model):
    """Some ``length`` consecutive variables in ``vars`` are equal.

    With ``values`` the repeated value must be one of them ("three heads in a row").
    """

    type: Literal["run"] = "run"
    vars: list[str] = Field(min_length=1)
    length: int = Field(ge=1)
    values: list[str] | None = None


class Multiplicities(_Model):
    """The multiset of ``vars`` has the given multiplicity pattern.

    The pattern lists how often each distinct value occurs, largest first: five cards
    by rank form a full house when the pattern is ``[3, 2]`` and two pair at
    ``[2, 2, 1]``.
    """

    type: Literal["multiplicities"] = "multiplicities"
    vars: list[str] = Field(min_length=1)
    pattern: list[int] = Field(min_length=1)


class Compare(_Model):
    """Two expressions compared, e.g. ``d1 + d2 == 7`` or ``max(d1, d2) >= 5``."""

    type: Literal["compare"] = "compare"
    left: Expr
    op: Op
    right: Expr


class AndEvent(_Model):
    """All of ``args`` hold. An empty ``and`` is always true."""

    type: Literal["and"] = "and"
    args: list[Event]


class OrEvent(_Model):
    """At least one of ``args`` holds. An empty ``or`` is always false."""

    type: Literal["or"] = "or"
    args: list[Event]


class NotEvent(_Model):
    type: Literal["not"] = "not"
    arg: Event


Event = Annotated[
    Union[
        CountConstraint,
        ValueConstraint,
        SumConstraint,
        VarCompare,
        InSet,
        AllDistinct,
        MaxCompare,
        MinCompare,
        Increasing,
        Run,
        Multiplicities,
        Compare,
        AndEvent,
        OrEvent,
        NotEvent,
    ],
    Field(discriminator="type"),
]

# Backwards-compatible names.
ConstraintSpec = Event
EventSpec = Event


# ── Queries ──────────────────────────────────────────────────────────────────


class ExpectationQuery(_Model):
    """``E[expr | constraints]``."""

    type: Literal["expectation"] = "expectation"
    expr: Expr


class VarianceQuery(_Model):
    """``Var[expr | constraints]``."""

    type: Literal["variance"] = "variance"
    expr: Expr


class DistributionQuery(_Model):
    """The full conditional PMF of ``expr``."""

    type: Literal["distribution"] = "distribution"
    expr: Expr


ValueQuery = Union[ExpectationQuery, VarianceQuery, DistributionQuery]
VALUE_QUERY_TYPES = (ExpectationQuery, VarianceQuery, DistributionQuery)

Query = Annotated[
    Union[
        CountConstraint,
        ValueConstraint,
        SumConstraint,
        VarCompare,
        InSet,
        AllDistinct,
        MaxCompare,
        MinCompare,
        Increasing,
        Run,
        Multiplicities,
        Compare,
        AndEvent,
        OrEvent,
        NotEvent,
        ExpectationQuery,
        VarianceQuery,
        DistributionQuery,
    ],
    Field(discriminator="type"),
]

EventNode = Union[
    CountConstraint,
    ValueConstraint,
    SumConstraint,
    VarCompare,
    InSet,
    AllDistinct,
    MaxCompare,
    MinCompare,
    Increasing,
    Run,
    Multiplicities,
    Compare,
    AndEvent,
    OrEvent,
    NotEvent,
]
ExprNode = Union[
    ConstExpr,
    VarExpr,
    SumExpr,
    CountExpr,
    MaxExpr,
    MinExpr,
    AddExpr,
    SubExpr,
    MulExpr,
    AbsExpr,
    IndicatorExpr,
]


# ── Puzzle ───────────────────────────────────────────────────────────────────


class PuzzleSpec(_Model):
    """A complete puzzle: variables, optional draws, constraints and a query."""

    schema_version: Literal[1] = 1
    variables: list[VariableSpec] = Field(default_factory=list)
    draws: list[DrawSpec] = Field(default_factory=list)
    constraints: list[Event] = Field(default_factory=list)
    query: Query

    @model_validator(mode="before")
    @classmethod
    def _migrate(cls, data: object) -> object:
        """Accept older specs: a missing ``schema_version`` means version 1."""
        if isinstance(data, dict) and data.get("schema_version") in (None, "1"):
            data = {**data, "schema_version": 1}
        return data

    @model_validator(mode="after")
    def validate_semantics(self) -> PuzzleSpec:
        _SemanticChecker(self).run()
        return self

    # Convenience views ---------------------------------------------------

    def all_variables(self) -> list[tuple[str, list[str]]]:
        """``(name, domain)`` of every variable, draws included, in model order."""
        out = [(v.name, list(v.domain)) for v in self.variables]
        for d in self.draws:
            out.extend((name, d.domain) for name in d.var_names)
        return out

    @property
    def query_kind(self) -> Literal["probability", "expectation", "variance", "distribution"]:
        if isinstance(self.query, ExpectationQuery):
            return "expectation"
        if isinstance(self.query, VarianceQuery):
            return "variance"
        if isinstance(self.query, DistributionQuery):
            return "distribution"
        return "probability"

    def state_space_size(self) -> int:
        """Number of joint assignments, ∏|domain|, before any reduction."""
        size = 1
        for _, dom in self.all_variables():
            size *= len(dom)
        return size


for _m in (
    MaxExpr,
    MinExpr,
    AddExpr,
    SubExpr,
    MulExpr,
    AbsExpr,
    IndicatorExpr,
    Compare,
    AndEvent,
    OrEvent,
    NotEvent,
    ExpectationQuery,
    VarianceQuery,
    DistributionQuery,
    PuzzleSpec,
):
    _m.model_rebuild()


# ── Semantic validation ──────────────────────────────────────────────────────


class _SemanticChecker:
    def __init__(self, spec: PuzzleSpec) -> None:
        self.spec = spec
        self.domains: dict[str, list[str]] = {}
        self.unordered: dict[str, frozenset[str]] = {}

    def run(self) -> None:
        spec = self.spec
        if not spec.variables and not spec.draws:
            raise ValueError("variables: a puzzle needs at least one variable or draw")
        for i, v in enumerate(spec.variables):
            self._declare(v.name, v.domain, f"variables[{i}].name")
            if v.parents is not None:
                self._check_parents(v, i)
        for i, d in enumerate(spec.draws):
            for name in d.var_names:
                self._declare(name, d.domain, f"draws[{i}].name")
            if not d.ordered:
                group = frozenset(d.var_names)
                for name in d.var_names:
                    self.unordered[name] = group
        for i, c in enumerate(spec.constraints):
            self.event(c, f"constraints[{i}]")
        q = spec.query
        if isinstance(q, VALUE_QUERY_TYPES):
            kind = self.expr(q.expr, "query.expr")
            if kind != "num":
                raise ValueError("query.expr: expectation and variance need a numeric expression")
        else:
            self.event(q, "query")

    def _declare(self, name: str, domain: list[str], path: str) -> None:
        if name in self.domains:
            raise ValueError(f"{path}: duplicate variable name {name!r}")
        self.domains[name] = domain

    def _check_parents(self, v: VariableSpec, i: int) -> None:
        assert v.parents is not None and v.cpt is not None
        path = f"variables[{i}]"
        parent_domains = []
        for p in v.parents:
            if p not in self.domains or p == v.name:
                raise ValueError(
                    f"{path}.parents: {p!r} must be a variable declared before {v.name!r}"
                )
            parent_domains.append(self.domains[p])
        expected = {",".join(combo) for combo in itertools.product(*parent_domains)}
        got = set(v.cpt)
        missing = sorted(expected - got)
        extra = sorted(got - expected)
        if missing:
            raise ValueError(f"{path}.cpt: missing rows for parent values {missing[:5]}")
        if extra:
            raise ValueError(f"{path}.cpt: unknown parent values {extra[:5]}")

    # helpers --------------------------------------------------------------

    def _var(self, name: str, path: str) -> list[str]:
        if name not in self.domains:
            raise ValueError(f"{path}: unknown variable {name!r}")
        return self.domains[name]

    def _vars(self, names: list[str], path: str) -> list[list[str]]:
        if len(set(names)) != len(names):
            raise ValueError(f"{path}: a variable is listed twice")
        doms = [self._var(n, path) for n in names]
        self._check_unordered(names, path, symmetric=True)
        return doms

    def _check_unordered(self, names: Sequence[str], path: str, *, symmetric: bool) -> None:
        """Atoms on unordered draws must treat the whole draw group symmetrically."""
        touched = {self.unordered[n] for n in names if n in self.unordered}
        for group in touched:
            if not symmetric or not group.issubset(names):
                raise ValueError(
                    f"{path}: draws {sorted(group)[0][:-1]!r}… are unordered, so an event "
                    "must use all of them symmetrically (count, sum, max, min, "
                    "all_distinct, multiplicities)"
                )

    def _numeric(self, names: list[str], path: str) -> None:
        for n in names:
            dom = self._var(n, path)
            if not all(is_int_literal(x) for x in dom):
                raise ValueError(
                    f"{path}: {n!r} has a non-integer domain, so it cannot be summed or ordered"
                )

    # events ---------------------------------------------------------------

    def event(self, e: EventNode, path: str) -> None:
        if isinstance(e, CountConstraint):
            doms = self._vars(e.vars, f"{path}.vars")
            union = set().union(*doms)
            unknown = [v for v in e.values if v not in union]
            if unknown:
                raise ValueError(f"{path}.values: {unknown[0]!r} is not in any listed domain")
        elif isinstance(e, ValueConstraint):
            dom = self._var(e.var, f"{path}.var")
            self._check_unordered([e.var], path, symmetric=False)
            if e.value not in dom:
                raise ValueError(f"{path}.value: {e.value!r} is not in the domain of {e.var!r}")
        elif isinstance(e, InSet):
            dom = self._var(e.var, f"{path}.var")
            self._check_unordered([e.var], path, symmetric=False)
            bad = [v for v in e.values if v not in dom]
            if bad:
                raise ValueError(f"{path}.values: {bad[0]!r} is not in the domain of {e.var!r}")
        elif isinstance(e, (SumConstraint, MaxCompare, MinCompare)):
            self._vars(e.vars, f"{path}.vars")
            self._numeric(e.vars, f"{path}.vars")
        elif isinstance(e, VarCompare):
            self._var(e.left, f"{path}.left")
            self._var(e.right, f"{path}.right")
            self._check_unordered([e.left, e.right], path, symmetric=False)
            if e.op in ORDER_OPS:
                self._numeric([e.left, e.right], path)
        elif isinstance(e, AllDistinct):
            self._vars(e.vars, f"{path}.vars")
        elif isinstance(e, Increasing):
            self._var_list_ordered(e.vars, f"{path}.vars")
            self._numeric(e.vars, f"{path}.vars")
        elif isinstance(e, Run):
            self._var_list_ordered(e.vars, f"{path}.vars")
            if e.length > len(e.vars):
                raise ValueError(f"{path}.length: longer than the number of variables")
            if e.values is not None:
                union = set().union(*(self.domains[v] for v in e.vars))
                bad = [v for v in e.values if v not in union]
                if bad:
                    raise ValueError(f"{path}.values: {bad[0]!r} is not in any listed domain")
        elif isinstance(e, Multiplicities):
            self._vars(e.vars, f"{path}.vars")
            if any(m < 1 for m in e.pattern) or sum(e.pattern) != len(e.vars):
                raise ValueError(
                    f"{path}.pattern: multiplicities must be positive and add up to "
                    f"{len(e.vars)}"
                )
        elif isinstance(e, Compare):
            lk = self.expr(e.left, f"{path}.left")
            rk = self.expr(e.right, f"{path}.right")
            if e.op in ORDER_OPS and (lk != "num" or rk != "num"):
                raise ValueError(f"{path}: {e.op} needs numeric expressions on both sides")
        elif isinstance(e, (AndEvent, OrEvent)):
            for j, a in enumerate(e.args):
                self.event(a, f"{path}.args[{j}]")
        elif isinstance(e, NotEvent):
            self.event(e.arg, f"{path}.arg")
        else:  # pragma: no cover - the discriminated union is exhaustive
            raise ValueError(f"{path}: unsupported event {type(e).__name__}")

    def _var_list_ordered(self, names: list[str], path: str) -> None:
        if len(set(names)) != len(names):
            raise ValueError(f"{path}: a variable is listed twice")
        for n in names:
            self._var(n, path)
        self._check_unordered(names, path, symmetric=False)

    # expressions ------------------------------------------------------------

    def expr(self, x: ExprNode, path: str) -> Literal["num", "sym"]:
        if isinstance(x, ConstExpr):
            return "num" if isinstance(x.value, int) else "sym"
        if isinstance(x, VarExpr):
            dom = self._var(x.name, f"{path}.name")
            self._check_unordered([x.name], path, symmetric=False)
            return "num" if all(is_int_literal(v) for v in dom) else "sym"
        if isinstance(x, SumExpr):
            self._vars(x.vars, f"{path}.vars")
            self._numeric(x.vars, f"{path}.vars")
            return "num"
        if isinstance(x, CountExpr):
            doms = self._vars(x.vars, f"{path}.vars")
            union = set().union(*doms)
            unknown = [v for v in x.values if v not in union]
            if unknown:
                raise ValueError(f"{path}.values: {unknown[0]!r} is not in any listed domain")
            return "num"
        if isinstance(x, (MaxExpr, MinExpr)):
            # max/min over plain variables of an unordered draw is symmetric.
            if all(isinstance(a, VarExpr) for a in x.args):
                names = [a.name for a in x.args if isinstance(a, VarExpr)]
                self._vars(names, f"{path}.args")
                self._numeric(names, f"{path}.args")
                return "num"
            self._all_num(x.args, f"{path}.args")
            return "num"
        if isinstance(x, (AddExpr, MulExpr)):
            self._all_num(x.args, f"{path}.args")
            return "num"
        if isinstance(x, SubExpr):
            self._all_num([x.left, x.right], path)
            return "num"
        if isinstance(x, AbsExpr):
            self._all_num([x.arg], f"{path}.arg")
            return "num"
        if isinstance(x, IndicatorExpr):
            self.event(x.event, f"{path}.event")
            return "num"
        raise ValueError(f"{path}: unsupported expression")  # pragma: no cover

    def _all_num(self, args: Sequence[ExprNode], path: str) -> None:
        for j, a in enumerate(args):
            if self.expr(a, f"{path}[{j}]") != "num":
                raise ValueError(f"{path}[{j}]: arithmetic needs a numeric expression")


def iter_events(e: EventNode) -> Iterator[EventNode]:
    """Yield ``e`` and every event nested inside it (including inside indicators)."""
    yield e
    if isinstance(e, (AndEvent, OrEvent)):
        for a in e.args:
            yield from iter_events(a)
    elif isinstance(e, NotEvent):
        yield from iter_events(e.arg)
    elif isinstance(e, Compare):
        yield from _expr_events(e.left)
        yield from _expr_events(e.right)


def _expr_events(x: ExprNode) -> Iterator[EventNode]:
    if isinstance(x, IndicatorExpr):
        yield from iter_events(x.event)
    elif isinstance(x, (MaxExpr, MinExpr, AddExpr, MulExpr)):
        for a in x.args:
            yield from _expr_events(a)
    elif isinstance(x, SubExpr):
        yield from _expr_events(x.left)
        yield from _expr_events(x.right)
    elif isinstance(x, AbsExpr):
        yield from _expr_events(x.arg)
