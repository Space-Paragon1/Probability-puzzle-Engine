"""Phase 4: the DP solver, symmetry reduction, the planner and Monte Carlo options."""

from __future__ import annotations

import time
from fractions import Fraction

import pytest

from ppe import solve
from ppe.core.exact import solve_exact
from ppe.core.model import Model
from ppe.core.monte_carlo import MonteCarloResult, solve_monte_carlo, wilson_interval, z_score
from ppe.core.planner import choose_plan
from ppe.core.result import ExactSolveResult, SolverError
from ppe.core.symmetry import exchangeable_units
from tests.helpers import q


def test_100d6_sum_is_exact_and_fast() -> None:
    spec = q("P(sum(d1..d100) >= 400)", dice=100)
    start = time.perf_counter()
    r = solve_exact(spec)
    elapsed = time.perf_counter() - start
    assert r.method == "dp"
    assert elapsed < 1.0
    assert r.fraction is not None
    assert 0.0015 < float(r.fraction) < 0.0021


def test_dp_handles_value_and_comparison_leaves() -> None:
    spec = q("P(d1 > d2 and d3 in {1, 2} | max(d1..d4) >= 3, min(d1..d4) <= 4)", dice=4)
    assert (
        solve_exact(spec, method="dp").fraction == solve_exact(spec, method="enumeration").fraction
    )


def test_dp_expectation_and_counts() -> None:
    spec = q("E[d1 + d2 + d3 | count(d1..d3 == 6) >= 1]", dice=3)
    dp = solve_exact(spec, method="dp")
    brute = solve_exact(spec, method="enumeration")
    assert dp.fraction == brute.fraction
    assert dp.counts == brute.counts


def test_dp_refuses_unsupported_atoms_and_dependent_models() -> None:
    with pytest.raises(SolverError, match="all_distinct"):
        solve_exact(q("P(all_distinct(d1..d3))", dice=3), method="dp")
    from ppe.library import get

    with pytest.raises(SolverError, match="independent"):
        solve_exact(get("monty-hall").spec(), method="dp")


def test_symmetry_groups() -> None:
    spec = q("P(sum(d1, d2) == 7 | d3 > d4)", dice=4)
    units = exchangeable_units(Model.from_spec(spec), spec)
    sizes = sorted(u.size for u in units)
    assert sizes == [1, 1, 2]


def test_symmetry_reduces_dice() -> None:
    spec = q("P(all_distinct(d1..d8))", dice=8)
    r = solve_exact(spec)
    assert r.method == "symmetry"
    assert r.fraction == Fraction(0)


def test_symmetry_with_trace_lists_representatives() -> None:
    spec = q("P(all_distinct(d1..d3))", dice=3)
    r = solve_exact(spec, method="symmetry", trace=True, max_trace=5)
    assert r.given_states
    assert len(r.given_states) <= 5
    assert any("representative" in n for n in r.notes)


def test_dp_with_trace_notes_no_states() -> None:
    r = solve_exact(q("P(sum(d1..d30) > 100)", dice=30), trace=True)
    assert r.method == "dp"
    assert r.given_states is None
    assert any("does not list" in n for n in r.notes)


def test_planner_reports_reason_and_falls_back_to_monte_carlo() -> None:
    spec = q("P(all_distinct(d1..d10))", variables=[], dice=10, sides=20)
    plan = choose_plan(Model.from_spec(spec), spec, allow_monte_carlo=True)
    assert plan.method == "monte_carlo"
    assert "estimated by sampling" in plan.reason
    r = solve(spec, seed=1, n_samples=2_000)
    assert isinstance(r, MonteCarloResult)
    assert "estimated by sampling" in r.reason


def test_planner_small_space_uses_enumeration() -> None:
    r = solve_exact(q("P(d1 + d2 == 7)", dice=2))
    assert r.method == "enumeration"
    assert "small" in r.reason


def test_solve_exact_never_samples() -> None:
    spec = q("P(all_distinct(d1..d10))", dice=10, sides=20)
    with pytest.raises(SolverError):
        solve(spec, method="exact")


def test_solve_api_methods() -> None:
    spec = q("P(d1 + d2 == 7)", dice=2)
    for m in ("auto", "exact", "enumeration", "symmetry", "dp"):
        r = solve(spec, method=m)  # type: ignore[arg-type]
        assert isinstance(r, ExactSolveResult)
        assert r.fraction == Fraction(1, 6)
    mc = solve(spec.model_dump(), method="monte_carlo", seed=1, n_samples=5_000)
    assert isinstance(mc, MonteCarloResult)
    assert abs(mc.probability - 1 / 6) < 0.03  # type: ignore[operator]


def test_distribution_falls_back_to_error_not_monte_carlo() -> None:
    spec = q("Dist[d1 + d2 + d3 + d4 + d5 + d6 + d7 + d8 + d9 + d10]", dice=10, sides=20)
    r = solve(spec)
    assert isinstance(r, ExactSolveResult)
    assert r.method == "dp"


# Monte Carlo ------------------------------------------------------------------------


def test_z_score_and_wilson() -> None:
    assert abs(z_score(0.95) - 1.959964) < 1e-5
    with pytest.raises(ValueError, match="between 0 and 1"):
        z_score(1.5)
    lo, hi = wilson_interval(0.5, 100, 0.95)
    assert lo < 0.5 < hi
    assert wilson_interval(0.5, 0, 0.95) == (0.0, 1.0)


def test_early_stopping_on_target_halfwidth() -> None:
    spec = q("P(d1 + d2 == 7)", dice=2)
    r = solve_monte_carlo(spec, n_samples=1_000_000, seed=1, target_halfwidth=0.01)
    assert r.stopped_early
    assert r.counts["trials"] < 1_000_000
    assert r.confidence_interval is not None
    assert (r.confidence_interval[1] - r.confidence_interval[0]) / 2 <= 0.01


def test_likelihood_weighting_beats_rejection_on_rare_evidence() -> None:
    from ppe.library import get

    spec = get("disease-test").spec()
    lw = solve_monte_carlo(spec, n_samples=5_000, seed=1)
    rej = solve_monte_carlo(spec, n_samples=5_000, seed=1, sampler="rejection")
    assert lw.sampler == "likelihood_weighting"
    assert rej.sampler == "rejection"
    assert lw.acceptance_rate == 1.0
    assert rej.acceptance_rate < 0.1
    assert lw.effective_sample_size > rej.effective_sample_size


def test_likelihood_weighting_with_draws_and_in_set() -> None:
    spec = q(
        "P(count(b1..b3 == red) == 3 | b1 in {red}, b2 == red)",
        draws=[{"name": "b", "population": {"red": 3, "blue": 3}, "n": 3}],
    )
    exact = float(solve_exact(spec).fraction)  # type: ignore[arg-type]
    r = solve_monte_carlo(spec, n_samples=20_000, seed=4)
    assert r.sampler == "likelihood_weighting"
    assert r.confidence_interval is not None
    assert r.confidence_interval[0] <= exact <= r.confidence_interval[1]


def test_likelihood_weighting_impossible_evidence() -> None:
    spec = q("P(c1 == H | c1 == H, c1 == T)", coins=1)
    r = solve_monte_carlo(spec, n_samples=200, seed=1)
    assert r.status == "no_accepted_samples"


def test_monte_carlo_rejects_variance() -> None:
    with pytest.raises(ValueError, match="probability and expectation"):
        solve_monte_carlo(q("Var[d1]", dice=1))


def test_expectation_estimate_property() -> None:
    r = solve_monte_carlo(q("E[d1]", dice=1), n_samples=5_000, seed=1, target_halfwidth=0.2)
    assert r.estimate == r.value
    assert abs(r.value - 3.5) < 0.2  # type: ignore[operator]
