"""Legacy coin-puzzle generator (``/generate/coin``), now with the non-triviality filter."""

from __future__ import annotations

import random

from ppe.dsl.schema import CountConstraint, PuzzleSpec, VariableSpec

MAX_COINS = 20


def _coin_vars(n: int) -> list[VariableSpec]:
    return [VariableSpec(name=f"c{i + 1}", domain=["H", "T"]) for i in range(n)]


def _candidate(rng: random.Random, n_coins: int) -> PuzzleSpec:
    vars_ = _coin_vars(n_coins)
    names = [v.name for v in vars_]
    op1 = rng.choice([">=", "<="])
    k1 = rng.randint(1, max(1, n_coins - 1))
    constraint = CountConstraint(values=["H"], vars=names, op=op1, k=k1)  # type: ignore[arg-type]
    k2 = rng.randint(0, n_coins)
    query = CountConstraint(values=["H"], vars=names, op="==", k=k2)
    return PuzzleSpec(variables=vars_, constraints=[constraint], query=query)


def generate_coin_puzzle(n_coins: int = 3, rng_seed: int | None = None) -> PuzzleSpec:
    """A random coin puzzle such as P(#H == 2 | #H >= 1).

    Candidates whose answer is 0 or 1, or whose condition is always true, are redrawn.
    With a single coin every such puzzle is trivial, so the last candidate is returned.
    """
    from ppe.core.exact import solve_exact
    from ppe.generate.quality import triviality

    if not 1 <= n_coins <= MAX_COINS:
        raise ValueError(f"n_coins must be between 1 and {MAX_COINS}")
    rng = random.Random(rng_seed)
    spec = _candidate(rng, n_coins)
    for _ in range(200):
        if triviality(spec, solve_exact(spec)) is None:
            return spec
        spec = _candidate(rng, n_coins)
    return spec
