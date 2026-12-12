"""Phase 2.6: exact and Monte Carlo answers agree statistically.

200 seeded puzzles from the generator families are solved both ways. A 95% interval
should cover the exact answer about 95% of the time; the test requires at least 90%,
which fails by chance with probability below 0.1% (binomial tail), and every run uses
fixed seeds, so it is deterministic.
"""

from __future__ import annotations

import random

from ppe.core.exact import solve_exact
from ppe.core.monte_carlo import solve_monte_carlo
from ppe.generate.families import FAMILY_FUNCS

N_PUZZLES = 200


def _puzzles() -> list:  # type: ignore[type-arg]
    rng = random.Random(2026)
    fams = sorted(f for f in FAMILY_FUNCS if f != "expected_value")
    out = []
    while len(out) < N_PUZZLES:
        spec = FAMILY_FUNCS[rng.choice(fams)](rng, rng.randint(0, 2))
        r = solve_exact(spec, max_states=200_000) if spec.state_space_size() < 10**7 else None
        if r is None or r.fraction is None or r.mass_given < 0.02:
            continue
        out.append((spec, r.fraction))
    return out


def test_wilson_interval_covers_exact_answer() -> None:
    covered = 0
    for i, (spec, exact) in enumerate(_puzzles()):
        mc = solve_monte_carlo(spec, n_samples=3_000, confidence=0.95, seed=i)
        assert mc.confidence_interval is not None
        lo, hi = mc.confidence_interval
        covered += lo <= float(exact) <= hi
    assert covered >= 0.90 * N_PUZZLES, f"coverage {covered}/{N_PUZZLES}"


def test_expectation_interval_covers_exact_answer() -> None:
    from tests.helpers import q

    spec = q("E[max(d1, d2, d3) | d1 != d2]", dice=3)
    exact = float(solve_exact(spec).fraction)  # type: ignore[arg-type]
    mc = solve_monte_carlo(spec, n_samples=40_000, seed=3)
    assert mc.kind == "expectation"
    assert mc.confidence_interval is not None
    lo, hi = mc.confidence_interval
    assert lo <= exact <= hi
