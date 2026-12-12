"""Legacy dice-puzzle generator (``/generate/dice``), now with the non-triviality filter."""

from __future__ import annotations

import random

from ppe.dsl.schema import CountConstraint, Event, PuzzleSpec, SumConstraint, VariableSpec

MAX_DICE = 10
MAX_SIDES = 20


def _dice_vars(n: int, n_sides: int) -> list[VariableSpec]:
    domain = [str(i) for i in range(1, n_sides + 1)]
    return [VariableSpec(name=f"d{i + 1}", domain=domain) for i in range(n)]


def _candidate(rng: random.Random, n_dice: int, n_sides: int) -> PuzzleSpec:
    vars_ = _dice_vars(n_dice, n_sides)
    names = [v.name for v in vars_]
    min_sum, max_sum = n_dice, n_dice * n_sides
    constraint: Event
    if rng.choice(["sum", "count"]) == "sum":
        op = rng.choice([">=", "<="])
        mid = (min_sum + max_sum) // 2
        k = rng.randint(min_sum + 1, mid) if op == ">=" else rng.randint(mid, max_sum - 1)
        constraint = SumConstraint(vars=names, op=op, k=k)  # type: ignore[arg-type]
    else:
        face = str(rng.randint(1, n_sides))
        op = rng.choice([">=", "<="])
        k = rng.randint(1, n_dice - 1) if n_dice > 1 else 1
        constraint = CountConstraint(values=[face], vars=names, op=op, k=k)  # type: ignore[arg-type]
    query: Event
    if rng.choice(["sum", "count"]) == "sum":
        query = SumConstraint(vars=names, op="==", k=rng.randint(min_sum, max_sum))
    else:
        face_q = str(rng.randint(1, n_sides))
        query = CountConstraint(values=[face_q], vars=names, op="==", k=rng.randint(0, n_dice))
    return PuzzleSpec(variables=vars_, constraints=[constraint], query=query)


def generate_dice_puzzle(
    n_dice: int = 2, n_sides: int = 6, rng_seed: int | None = None
) -> PuzzleSpec:
    """A random dice puzzle (sum or face-count constraint and query), redrawn until it
    is non-trivial. Solved with the planner, so large puzzles stay fast."""
    from ppe.core.exact import solve_exact
    from ppe.generate.quality import triviality

    if not 1 <= n_dice <= MAX_DICE or not 2 <= n_sides <= MAX_SIDES:
        raise ValueError(f"use 1–{MAX_DICE} dice with 2–{MAX_SIDES} sides")
    rng = random.Random(rng_seed)
    spec = _candidate(rng, n_dice, n_sides)
    for _ in range(200):
        if triviality(spec, solve_exact(spec)) is None:
            return spec
        spec = _candidate(rng, n_dice, n_sides)
    return spec
