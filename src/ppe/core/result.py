"""Result types shared by the exact solvers."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from fractions import Fraction
from typing import Literal

from ppe.core.model import Value

Status = Literal["ok", "undefined_condition"]
Method = Literal["enumeration", "symmetry", "dp", "monte_carlo"]
QueryKind = Literal["probability", "expectation", "variance", "distribution"]


class SolverError(ValueError):
    """A puzzle that cannot be solved as asked. ``code`` is machine-readable."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class StateSpaceTooLarge(SolverError):
    def __init__(self, size: int, limit: int, hint: str = "") -> None:
        msg = (
            f"the state space has {size:,} states, above the limit of {limit:,}. "
            "Use method 'auto' (which can pick the dynamic-programming solver) or "
            "'monte_carlo'" + (f"; {hint}" if hint else "")
        )
        super().__init__("state_space_too_large", msg)
        self.size = size
        self.limit = limit


@dataclass
class TargetTable:
    """What every exact backend computes.

    ``by_value`` maps each value of the query target (1/0 for an event) to its
    probability mass over the states that satisfy the constraints. Masses are
    absolute: ``mass_given`` is P(constraints).
    """

    mass_given: Fraction
    by_value: dict[Value, Fraction]
    counts: dict[str, int]
    given_states: list[dict[str, str]] | None = None
    hit_states: list[dict[str, str]] | None = None
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ExactSolveResult:
    """An exact answer.

    For probability queries ``probability``/``fraction`` hold P(query | constraints).
    For expectation and variance queries ``value``/``fraction`` hold the answer, and
    ``probability`` is ``None``. For distribution queries ``distribution`` holds the
    conditional PMF. When P(constraints) = 0 every answer field is ``None`` and
    ``status`` is ``"undefined_condition"``.
    """

    probability: float | None
    counts: dict[str, int]
    weighted: bool = False
    given_states: list[dict[str, str]] | None = None
    hit_states: list[dict[str, str]] | None = None
    fraction: Fraction | None = None
    status: Status = "ok"
    kind: QueryKind = "probability"
    value: Fraction | None = None
    distribution: list[tuple[Value, Fraction]] | None = None
    mass_given: Fraction = Fraction(0)
    mass_hit: Fraction | None = None
    method: Method = "enumeration"
    reason: str = ""
    notes: tuple[str, ...] = ()

    @property
    def defined(self) -> bool:
        return self.status == "ok"

    @property
    def answer(self) -> Fraction | None:
        """The headline number as an exact fraction (probability, E or Var)."""
        return self.fraction


def finalize(
    table: TargetTable,
    kind: QueryKind,
    *,
    weighted: bool,
    method: Method,
    reason: str,
) -> ExactSolveResult:
    """Turn a :class:`TargetTable` into the answer to the query."""
    base = ExactSolveResult(
        probability=None,
        counts=table.counts,
        weighted=weighted,
        given_states=table.given_states,
        hit_states=table.hit_states,
        kind=kind,
        mass_given=table.mass_given,
        method=method,
        reason=reason,
        notes=tuple(table.notes),
    )
    g = table.mass_given
    if g == 0:
        return replace(base, status="undefined_condition")
    if kind == "probability":
        hit = sum((m for v, m in table.by_value.items() if v), Fraction(0))
        frac = hit / g
        return replace(base, probability=float(frac), fraction=frac, mass_hit=hit)
    if kind == "distribution":
        dist = sorted(
            ((v, m / g) for v, m in table.by_value.items() if m), key=lambda t: _sort_key(t[0])
        )
        return replace(base, distribution=dist)
    numeric = [(_as_fraction(v), m) for v, m in table.by_value.items()]
    mean = sum((v * m for v, m in numeric), Fraction(0)) / g
    if kind == "expectation":
        return replace(base, value=mean, fraction=mean)
    second = sum((v * v * m for v, m in numeric), Fraction(0)) / g
    var = second - mean * mean
    return replace(base, value=var, fraction=var)


def _as_fraction(v: Value) -> Fraction:
    if isinstance(v, str):  # pragma: no cover - validation rejects non-numeric targets
        raise TypeError(f"non-numeric value {v!r} in an expectation")
    return Fraction(v)


def _sort_key(v: Value) -> tuple[int, int | str]:
    return (0, v) if isinstance(v, int) else (1, v)


def format_fraction(f: Fraction | None) -> str | None:
    """``"1/3"``, ``"2"`` or ``None``."""
    if f is None:
        return None
    return str(f.numerator) if f.denominator == 1 else f"{f.numerator}/{f.denominator}"


def format_count(n: int) -> str:
    """``"1,296"`` for ordinary counts, ``"6.53 × 10^77"`` past a quadrillion."""
    if n < 10**15:
        return f"{n:,}"
    digits = len(str(n)) - 1
    return f"{n / 10**digits:.2f} × 10^{digits}" if digits < 300 else f"10^{digits}"
