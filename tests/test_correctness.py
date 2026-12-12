"""Phase 2: exact fractions, undefined conditioning, validation and limits."""

from __future__ import annotations

from fractions import Fraction

import pytest
from pydantic import ValidationError

from ppe.core.exact import solve_exact
from ppe.core.monte_carlo import solve_monte_carlo
from ppe.core.result import SolverError, StateSpaceTooLarge
from ppe.dsl.schema import PuzzleSpec, VariableSpec, parse_weight
from tests.helpers import coins, dice, spec

CNT_H = {"type": "count_eq", "values": ["H"], "vars": ["c1", "c2"], "op": "==", "k": 2}


# ── 2.1 Exact rational arithmetic ────────────────────────────────────────────


def test_three_way_split_is_exactly_one_third() -> None:
    s = spec(
        [{"name": "x", "domain": ["a", "b", "c"], "weights": ["1/3", "1/3", "1/3"]}],
        {"type": "value_eq", "var": "x", "value": "a"},
    )
    r = solve_exact(s)
    assert r.fraction == Fraction(1, 3)
    assert r.probability == 1 / 3


def test_decimal_weights_are_read_as_decimals() -> None:
    s = spec(
        [{"name": "x", "domain": ["a", "b"], "weights": [0.1, 0.9]}],
        {"type": "value_eq", "var": "x", "value": "a"},
    )
    assert solve_exact(s).fraction == Fraction(1, 10)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("1/3", Fraction(1, 3)), (0.25, Fraction(1, 4)), (3, Fraction(3)), (" 2/4 ", Fraction(1, 2))],
)
def test_parse_weight(raw: object, expected: Fraction) -> None:
    assert parse_weight(raw) == expected  # type: ignore[arg-type]


@pytest.mark.parametrize("raw", ["abc", "1/0", ""])
def test_parse_weight_rejects_garbage(raw: str) -> None:
    with pytest.raises(ValueError, match="invalid weight"):
        parse_weight(raw)


def test_weighted_explanation_fraction_uses_mass_not_counts() -> None:
    from ppe.core.explanation import explain

    s = spec(coins(2, weights=[3, 1]), CNT_H, {**CNT_H, "op": ">=", "k": 1})
    r = solve_exact(s)
    assert r.fraction == Fraction(3, 5)
    assert "3/5" in explain(s, r)
    assert "1/3" not in explain(s, r)


# ── 2.2 Undefined conditioning ───────────────────────────────────────────────


def test_impossible_condition_is_undefined() -> None:
    s = spec(
        dice(2),
        {"type": "sum_eq", "vars": ["d1", "d2"], "op": "==", "k": 7},
        {"type": "sum_eq", "vars": ["d1", "d2"], "op": ">", "k": 12},
    )
    r = solve_exact(s)
    assert r.status == "undefined_condition"
    assert r.probability is None
    assert r.fraction is None
    assert not r.defined


def test_monte_carlo_with_no_accepted_sample_gives_no_estimate() -> None:
    s = spec(
        dice(2),
        {"type": "sum_eq", "vars": ["d1", "d2"], "op": "==", "k": 7},
        {"type": "sum_eq", "vars": ["d1", "d2"], "op": ">", "k": 12},
    )
    r = solve_monte_carlo(s, n_samples=500, seed=1)
    assert r.status == "no_accepted_samples"
    assert r.probability is None
    assert r.confidence_interval is None
    assert r.warnings


def test_monte_carlo_warns_on_low_acceptance() -> None:
    s = spec(
        dice(3),
        {"type": "value_eq", "var": "d1", "value": "6"},
        {"type": "sum_eq", "vars": ["d1", "d2", "d3"], "op": "==", "k": 18},
    )
    r = solve_monte_carlo(s, n_samples=3000, seed=2, sampler="rejection")
    assert any("satisfied the constraints" in w for w in r.warnings)


# ── 2.3 Semantic validation ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("variables", "query", "message"),
    [
        (coins(2) + coins(1), CNT_H, "duplicate variable name 'c1'"),
        (coins(2), {"type": "value_eq", "var": "c9", "value": "H"}, "unknown variable 'c9'"),
        (coins(2), {"type": "value_eq", "var": "c1", "value": "X"}, "not in the domain"),
        (coins(2), {"type": "sum_eq", "vars": ["c1"], "op": "==", "k": 1}, "non-integer domain"),
        (coins(2), {**CNT_H, "values": ["h"]}, "not in any listed domain"),
        (coins(2), {**CNT_H, "vars": ["c1", "c1"]}, "listed twice"),
        (
            [{"name": "x", "domain": ["a", "a"]}],
            {"type": "value_eq", "var": "x", "value": "a"},
            "duplicate values",
        ),
        (
            [{"name": "x", "domain": []}],
            {"type": "value_eq", "var": "x", "value": "a"},
            "at least 1",
        ),
        (
            [{"name": "x", "domain": ["a", "b"], "weights": [1]}],
            {"type": "value_eq", "var": "x", "value": "a"},
            "same length",
        ),
        (
            [{"name": "x", "domain": ["a", "b"], "weights": [-1, 2]}],
            {"type": "value_eq", "var": "x", "value": "a"},
            "non-negative",
        ),
        (
            [{"name": "x", "domain": ["a", "b"], "weights": [0, 0]}],
            {"type": "value_eq", "var": "x", "value": "a"},
            "all be zero",
        ),
    ],
)
def test_semantic_errors_name_the_field(
    variables: list[dict[str, object]], query: dict[str, object], message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        spec(variables, query)  # type: ignore[arg-type]


def test_error_path_names_the_constraint_index() -> None:
    with pytest.raises(ValidationError, match=r"constraints\[1\]\.var: unknown variable"):
        spec(coins(2), CNT_H, CNT_H, {"type": "value_eq", "var": "zz", "value": "H"})


def test_negative_k_is_allowed() -> None:
    s = spec(
        [
            {"name": "x", "domain": ["-2", "-1", "0", "1"]},
            {"name": "y", "domain": ["-2", "-1", "0", "1"]},
        ],
        {"type": "sum_eq", "vars": ["x", "y"], "op": "<=", "k": -3},
    )
    assert solve_exact(s).fraction == Fraction(3, 16)


def test_extra_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        PuzzleSpec.model_validate(
            {
                "variables": coins(1),
                "query": {"type": "value_eq", "var": "c1", "value": "H", "oops": 1},
            }
        )


def test_puzzle_needs_a_variable() -> None:
    with pytest.raises(ValidationError, match="at least one variable"):
        PuzzleSpec.model_validate({"variables": [], "query": {"type": "and", "args": []}})


def test_variable_weight_and_parent_rules() -> None:
    with pytest.raises(ValidationError, match="not both"):
        VariableSpec(name="x", domain=["a"], weights=[1], parents=["y"], cpt={"a": [1]})
    with pytest.raises(ValidationError, match="parents need a cpt"):
        VariableSpec(name="x", domain=["a"], parents=["y"])
    with pytest.raises(ValidationError, match="cpt needs parents"):
        VariableSpec(name="x", domain=["a"], cpt={"a": [1]})
    with pytest.raises(ValidationError, match="empty value"):
        VariableSpec(name="x", domain=["a", ""])


# ── 2.4 Limits ───────────────────────────────────────────────────────────────


def test_state_space_limit_is_enforced_with_a_hint() -> None:
    s = spec(dice(10, 20), {"type": "all_distinct", "vars": [f"d{i}" for i in range(1, 11)]})
    with pytest.raises(StateSpaceTooLarge, match="monte_carlo") as info:
        solve_exact(s, method="enumeration")
    assert info.value.code == "state_space_too_large"
    assert info.value.size == 20**10


def test_custom_limit() -> None:
    s = spec(dice(3), {"type": "all_distinct", "vars": ["d1", "d2", "d3"]})
    with pytest.raises(SolverError):
        solve_exact(s, method="enumeration", max_states=100)
    assert solve_exact(s, max_states=1000).fraction == Fraction(5, 9)


def test_monte_carlo_work_is_capped() -> None:
    from ppe.core import monte_carlo

    s = spec(coins(4), {"type": "value_eq", "var": "c1", "value": "H"})
    old = monte_carlo.MAX_WORK
    monte_carlo.MAX_WORK = 4_000
    try:
        r = solve_monte_carlo(s, n_samples=1_000_000, seed=1)
    finally:
        monte_carlo.MAX_WORK = old
    assert r.counts["trials"] == 1_000


def test_monte_carlo_time_cap() -> None:
    s = spec(coins(4), {"type": "value_eq", "var": "c1", "value": "H"})
    r = solve_monte_carlo(s, n_samples=10_000_000, seed=1, max_seconds=0.0)
    assert r.stopped_early
    assert r.counts["trials"] < 10_000_000
