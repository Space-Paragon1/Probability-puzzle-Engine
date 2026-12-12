"""The public solving API.

>>> from ppe import solve, parse
>>> spec = parse("P(d1 + d2 == 7 | d1 != d2)", dice=2)
>>> solve(spec).fraction
Fraction(1, 5)
"""

from __future__ import annotations

from typing import Any, Literal

from ppe.core.exact import run_plan, solve_exact
from ppe.core.explanation import Explanation, build_explanation
from ppe.core.model import Model
from ppe.core.monte_carlo import MonteCarloResult, solve_monte_carlo
from ppe.core.planner import ExactMethod, choose_plan
from ppe.core.result import ExactSolveResult, SolverError
from ppe.dsl.schema import AndEvent, DrawSpec, PuzzleSpec, VariableSpec

Method = Literal["auto", "exact", "enumeration", "symmetry", "dp", "monte_carlo"]

__all__ = ["explain", "naive_result", "solve", "solve_exact"]


def _coerce(spec: PuzzleSpec | dict[str, Any]) -> PuzzleSpec:
    return spec if isinstance(spec, PuzzleSpec) else PuzzleSpec.model_validate(spec)


def solve(
    spec: PuzzleSpec | dict[str, Any],
    method: Method = "auto",
    *,
    trace: bool = False,
    max_trace: int = 50,
    max_states: int | None = None,
    n_samples: int = 100_000,
    confidence: float = 0.95,
    seed: int | None = None,
) -> ExactSolveResult | MonteCarloResult:
    """Solve a puzzle.

    ``auto`` picks the cheapest exact method and falls back to Monte Carlo only when
    no exact method fits under ``max_states``. ``exact`` never samples. The result's
    ``method`` and ``reason`` say what was done and why.
    """
    puzzle = _coerce(spec)
    if method == "monte_carlo":
        return solve_monte_carlo(puzzle, n_samples=n_samples, confidence=confidence, seed=seed)
    model = Model.from_spec(puzzle)
    exact: ExactMethod = method if method in ("enumeration", "symmetry", "dp") else "auto"
    plan = choose_plan(
        model, puzzle, exact, max_states=max_states, allow_monte_carlo=method == "auto"
    )
    if plan.method == "monte_carlo":
        mc = solve_monte_carlo(puzzle, n_samples=n_samples, confidence=confidence, seed=seed)
        from dataclasses import replace

        return replace(mc, reason=f"{plan.reason}; {mc.reason}")
    return run_plan(model, puzzle, plan, trace=trace, max_trace=max_trace)


def naive_result(spec: PuzzleSpec) -> ExactSolveResult | None:
    """The answer you get by ignoring the constraints (the usual wrong answer)."""
    if not spec.constraints or spec.query_kind != "probability":
        return None
    data = spec.model_dump(mode="json", exclude_none=True)
    data["constraints"] = []
    try:
        return solve_exact(PuzzleSpec.model_validate(data))
    except SolverError:
        return None


def explain(spec: PuzzleSpec | dict[str, Any], **kwargs: Any) -> Explanation:
    """Solve exactly and return a structured, step-by-step explanation."""
    puzzle = _coerce(spec)
    result = solve_exact(puzzle, **kwargs)
    return build_explanation(puzzle, result, naive_result(puzzle))


def parse(
    text: str,
    *,
    variables: list[dict[str, Any]] | None = None,
    draws: list[dict[str, Any]] | None = None,
    coins: int = 0,
    dice: int = 0,
    sides: int = 6,
) -> PuzzleSpec:
    """Build a puzzle from a text query.

    ``coins=n`` adds ``c1..cn`` over ``{H, T}`` and ``dice=n`` adds ``d1..dn`` over
    ``1..sides``; ``variables`` and ``draws`` take DSL dictionaries.

    >>> parse("P(count(c1..c3 == H) >= 2)", coins=3).query.type
    'count_eq'
    """
    from ppe.dsl.text import apply_query

    vs: list[dict[str, Any]] = list(variables or [])
    vs += [{"name": f"c{i}", "domain": ["H", "T"]} for i in range(1, coins + 1)]
    dom = [str(i) for i in range(1, sides + 1)]
    vs += [{"name": f"d{i}", "domain": dom} for i in range(1, dice + 1)]
    base = PuzzleSpec.model_construct(
        variables=[VariableSpec.model_validate(v) for v in vs],
        draws=[DrawSpec.model_validate(d) for d in draws or []],
        constraints=[],
        query=AndEvent(args=[]),
    )
    return apply_query(base, text)
