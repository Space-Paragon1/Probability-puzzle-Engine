"""Exact solving: P(query | constraints), E[X | ...], Var[X | ...] and full PMFs.

:func:`solve_exact` compiles the puzzle, lets :mod:`ppe.core.planner` pick between
enumeration, symmetry reduction and the DP solver, and returns an
:class:`~ppe.core.result.ExactSolveResult` whose answers are exact fractions.
"""

from __future__ import annotations

from ppe.core.dp import dp_table
from ppe.core.enumerate import enumerate_table
from ppe.core.evaluate import compile_given, compile_target
from ppe.core.model import Model
from ppe.core.planner import ExactMethod, Plan, choose_plan
from ppe.core.result import ExactSolveResult, SolverError, finalize
from ppe.core.symmetry import symmetric_table
from ppe.dsl.schema import PuzzleSpec

__all__ = ["ExactSolveResult", "run_plan", "solve_exact"]


def solve_exact(
    puzzle: PuzzleSpec,
    trace: bool = False,
    max_trace: int = 50,
    *,
    method: ExactMethod = "auto",
    max_states: int | None = None,
) -> ExactSolveResult:
    """Solve ``puzzle`` exactly.

    If ``trace`` is true, up to ``max_trace`` states satisfying the constraints
    (``given_states``) and the query (``hit_states``) are returned as well.
    """
    model = Model.from_spec(puzzle)
    plan = choose_plan(model, puzzle, method, max_states=max_states)
    return run_plan(model, puzzle, plan, trace=trace, max_trace=max_trace)


def run_plan(
    model: Model,
    puzzle: PuzzleSpec,
    plan: Plan,
    *,
    trace: bool = False,
    max_trace: int = 50,
) -> ExactSolveResult:
    if plan.method == "dp":
        assert plan.dp is not None
        table = dp_table(plan.dp)
        if trace:
            table.notes.append("The DP solver does not list individual states.")
    else:
        given = compile_given(model, puzzle)
        target = compile_target(model, puzzle)
        if plan.method == "symmetry":
            table = symmetric_table(
                model, plan.units, given, target, trace=trace, max_trace=max_trace
            )
        elif plan.method == "enumeration":
            table = enumerate_table(model, given, target, trace=trace, max_trace=max_trace)
        else:
            raise SolverError("method_not_applicable", f"{plan.method} is not an exact method")
    return finalize(
        table,
        puzzle.query_kind,
        weighted=model.weighted,
        method=plan.method,
        reason=plan.reason,
    )
