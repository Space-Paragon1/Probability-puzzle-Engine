"""Pick an exact method for a puzzle, or fall back to Monte Carlo.

The planner estimates the work each exact method would do:

* ``enumeration`` visits every assignment, ∏|domain|;
* ``symmetry`` visits one state per multiset of each exchangeable class;
* ``dp`` visits (distinct statistic values) × (values per variable).

It picks the cheapest method under the state limit and says why. When no exact method
fits, ``auto`` falls back to Monte Carlo for probability and expectation queries.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Literal

from ppe.core.dp import DPPlan, NotDPable, plan_dp
from ppe.core.model import Model
from ppe.core.result import Method, SolverError, StateSpaceTooLarge, format_count
from ppe.core.symmetry import Unit, exchangeable_units, reduced_size
from ppe.dsl.schema import PuzzleSpec

ExactMethod = Literal["auto", "enumeration", "symmetry", "dp"]

#: Default limit on the number of states (or DP work units) an exact solve may visit.
DEFAULT_MAX_STATES = int(os.environ.get("PPE_MAX_STATES", str(10**7)))
#: Below this size, plain enumeration is used: it is simple and can trace every state.
SMALL_STATE_SPACE = 100_000


@dataclass
class Plan:
    method: Method
    reason: str
    cost: int  # estimated work, used to rank methods
    full_size: int
    size: int = 0  # states (or DP steps) visited, compared with the limit
    units: list[Unit] = field(default_factory=list)
    dp: DPPlan | None = None


def choose_plan(
    model: Model,
    spec: PuzzleSpec,
    method: ExactMethod = "auto",
    *,
    max_states: int | None = None,
    allow_monte_carlo: bool = False,
) -> Plan:
    limit = DEFAULT_MAX_STATES if max_states is None else max_states
    full = model.state_space_size()
    n = max(1, model.n)

    if method == "enumeration":
        if full > limit:
            raise StateSpaceTooLarge(full, limit)
        return Plan(
            "enumeration",
            f"enumeration was requested ({format_count(full)} states)",
            full * n,
            full,
            full,
        )

    if method == "auto" and full <= min(SMALL_STATE_SPACE, limit):
        return Plan(
            "enumeration",
            f"the state space is small ({format_count(full)} states), so every state is enumerated",
            full * n,
            full,
            full,
        )

    candidates: list[Plan] = []
    dp_error = ""
    if method in ("auto", "dp"):
        try:
            dp = plan_dp(model, spec)
            cost = dp.estimated_cost()
            candidates.append(
                Plan(
                    "dp",
                    f"the events depend on {len(dp.stats)} statistic(s) with at most "
                    f"{format_count(dp.estimated_states())} joint values, so the variables are "
                    f"folded one at a time (≈{format_count(cost)} steps instead of "
                    f"{format_count(full)} states)",
                    cost,
                    full,
                    cost,
                    dp=dp,
                )
            )
        except NotDPable as exc:
            dp_error = str(exc)
            if method == "dp":
                raise SolverError("method_not_applicable", dp_error) from exc
    if method in ("auto", "symmetry"):
        units = exchangeable_units(model, spec)
        reduced = reduced_size(model, units)
        if any(u.size > 1 for u in units) or method == "symmetry":
            groups = sum(1 for u in units if u.size > 1)
            candidates.append(
                Plan(
                    "symmetry",
                    f"{groups} group(s) of exchangeable variables are enumerated by counts "
                    f"({format_count(reduced)} reduced states instead of {format_count(full)})",
                    reduced * n,
                    full,
                    reduced,
                    units=units,
                )
            )
    if method == "auto":
        candidates.append(
            Plan(
                "enumeration", f"enumerating all {format_count(full)} states", full * n, full, full
            )
        )

    order = {"dp": 0, "symmetry": 1, "enumeration": 2}
    fitting = sorted(
        (p for p in candidates if p.size <= limit), key=lambda p: (p.cost, order[p.method])
    )
    if fitting:
        return fitting[0]
    best = min((p.size for p in candidates), default=full)
    if allow_monte_carlo and spec.query_kind in ("probability", "expectation"):
        return Plan(
            "monte_carlo",
            f"every exact method needs more than {format_count(limit)} steps "
            f"(best: {format_count(best)}), "
            "so the answer is estimated by sampling",
            0,
            full,
            0,
        )
    hint = dp_error or ""
    raise StateSpaceTooLarge(best, limit, hint)
