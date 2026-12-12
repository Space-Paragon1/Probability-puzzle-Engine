"""Phase 3: boolean composition, new atoms, draws, dependent variables, E/Var/PMF."""

from __future__ import annotations

from fractions import Fraction

import pytest
from pydantic import ValidationError

from ppe.core.exact import solve_exact
from ppe.dsl.schema import SCHEMA_VERSION, PuzzleSpec
from tests.helpers import coins, dice, q, spec


def P(text: str, **kw: object) -> Fraction | None:
    return solve_exact(q(text, **kw)).fraction  # type: ignore[arg-type]


# 3.1 boolean composition -----------------------------------------------------


def test_and_or_not() -> None:
    assert P("P(d1 == 6 and d2 == 6)", dice=2) == Fraction(1, 36)
    assert P("P(d1 == 6 or d2 == 6)", dice=2) == Fraction(11, 36)
    assert P("P(not (d1 == 6 or d2 == 6))", dice=2) == Fraction(25, 36)
    assert P("P(d1 != d2)", dice=2) == Fraction(5, 6)


def test_empty_and_or() -> None:
    assert P("P(true)", coins=1) == 1
    assert P("P(false)", coins=1) == 0


# 3.2 atoms ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "kw", "answer"),
    [
        ("P(d1 > d2)", {"dice": 2}, Fraction(5, 12)),
        ("P(d1 in {1, 2, 3})", {"dice": 1}, Fraction(1, 2)),
        ("P(all_distinct(d1..d3))", {"dice": 3}, Fraction(5, 9)),
        ("P(max(d1, d2) >= 5)", {"dice": 2}, Fraction(5, 9)),
        ("P(min(d1, d2) == 1)", {"dice": 2}, Fraction(11, 36)),
        ("P(increasing(d1..d3))", {"dice": 3}, Fraction(5, 54)),
        ("P(nondecreasing(d1, d2))", {"dice": 2}, Fraction(7, 12)),
        ("P(run(2, c1..c3 == H))", {"coins": 3}, Fraction(3, 8)),
        ("P(run(2, c1..c3))", {"coins": 3}, Fraction(3, 4)),
        ("P(run(2, c1..c4 in {H}))", {"coins": 4}, Fraction(1, 2)),
        ("P(multiplicities(d1..d3) == [2, 1])", {"dice": 3}, Fraction(5, 12)),
        ("P(abs(d1 - d2) == 1)", {"dice": 2}, Fraction(5, 18)),
        ("P(d1 * d2 == 6)", {"dice": 2}, Fraction(1, 9)),
        ("P(2 * d1 - d2 > 5)", {"dice": 2}, Fraction(1, 3)),
        ("P(-d1 + 7 == d2)", {"dice": 2}, Fraction(1, 6)),
        ("P(count(c1..c3 in {H, T}) == 3)", {"coins": 3}, Fraction(1)),
    ],
)
def test_atoms(text: str, kw: dict[str, int], answer: Fraction) -> None:
    assert P(text, **kw) == answer


def test_string_vs_number_equality_compares_text() -> None:
    s = spec(
        dice(1),
        {
            "type": "compare",
            "left": {"type": "var", "name": "d1"},
            "op": "==",
            "right": {"type": "const", "value": "3"},
        },
    )
    assert solve_exact(s).fraction == Fraction(1, 6)


def test_ordering_needs_numbers() -> None:
    with pytest.raises(ValidationError, match="numeric"):
        spec(
            coins(1),
            {
                "type": "compare",
                "left": {"type": "var", "name": "c1"},
                "op": ">",
                "right": {"type": "const", "value": 1},
            },
        )
    with pytest.raises(ValidationError, match="non-integer"):
        spec(coins(2), {"type": "var_cmp", "left": "c1", "op": ">", "right": "c2"})
    with pytest.raises(ValidationError, match="arithmetic"):
        spec(
            coins(2),
            {
                "type": "expectation",
                "expr": {"type": "add", "args": [{"type": "var", "name": "c1"}]},
            },
        )


def test_atom_validation() -> None:
    with pytest.raises(ValidationError, match="longer than"):
        spec(coins(2), {"type": "run", "vars": ["c1", "c2"], "length": 3})
    with pytest.raises(ValidationError, match="add up to"):
        spec(dice(3), {"type": "multiplicities", "vars": ["d1", "d2", "d3"], "pattern": [2, 2]})
    with pytest.raises(ValidationError, match="not in any listed domain"):
        spec(coins(2), {"type": "run", "vars": ["c1", "c2"], "length": 2, "values": ["X"]})
    with pytest.raises(ValidationError, match="not in the domain"):
        spec(coins(2), {"type": "in_set", "var": "c1", "values": ["X"]})


# 3.3 draws without replacement -------------------------------------------------


def test_ordered_draws_first_is_red() -> None:
    s = spec(
        [],
        {"type": "value_eq", "var": "b1", "value": "red"},
        draws=[{"name": "b", "population": {"red": 3, "blue": 2}, "n": 2}],
    )
    assert solve_exact(s).fraction == Fraction(3, 5)


def test_second_draw_given_first() -> None:
    s = spec(
        [],
        {"type": "value_eq", "var": "b2", "value": "red"},
        {"type": "value_eq", "var": "b1", "value": "red"},
        draws=[{"name": "b", "population": {"red": 3, "blue": 2}, "n": 2}],
    )
    assert solve_exact(s).fraction == Fraction(1, 2)


def test_draw_everything() -> None:
    s = spec(
        [],
        {"type": "all_distinct", "vars": ["b1", "b2", "b3"]},
        draws=[{"name": "b", "population": {"r": 1, "g": 1, "b": 1}, "n": 3}],
    )
    assert solve_exact(s).fraction == 1


def test_unordered_draws_must_be_used_symmetrically() -> None:
    with pytest.raises(ValidationError, match="unordered"):
        spec(
            [],
            {"type": "value_eq", "var": "b1", "value": "red"},
            draws=[{"name": "b", "population": {"red": 3, "blue": 2}, "n": 2, "ordered": False}],
        )
    with pytest.raises(ValidationError, match="unordered"):
        spec(
            [],
            {"type": "count_eq", "vars": ["b1"], "values": ["red"], "op": "==", "k": 1},
            draws=[{"name": "b", "population": {"red": 3, "blue": 2}, "n": 2, "ordered": False}],
        )


def test_draw_validation() -> None:
    with pytest.raises(ValidationError, match="cannot draw"):
        spec([], {"type": "and", "args": []}, draws=[{"name": "b", "population": {"r": 1}, "n": 2}])
    with pytest.raises(ValidationError, match="non-negative"):
        spec(
            [],
            {"type": "and", "args": []},
            draws=[{"name": "b", "population": {"r": -1, "g": 3}, "n": 1}],
        )
    with pytest.raises(ValidationError, match="duplicate variable"):
        spec(
            [{"name": "b1", "domain": ["x"]}],
            {"type": "and", "args": []},
            draws=[{"name": "b", "population": {"r": 2}, "n": 1}],
        )


def test_zero_count_category_is_dropped() -> None:
    s = spec(
        [],
        {"type": "count_eq", "vars": ["b1", "b2"], "values": ["r"], "op": "==", "k": 2},
        draws=[{"name": "b", "population": {"r": 2, "g": 0}, "n": 2}],
    )
    assert solve_exact(s).fraction == 1


# 3.4 dependent variables -------------------------------------------------------


def test_cpt_validation() -> None:
    base = [{"name": "a", "domain": ["x", "y"]}]
    with pytest.raises(ValidationError, match="declared before"):
        spec(
            [{"name": "b", "domain": ["p"], "parents": ["a"], "cpt": {"x": [1], "y": [1]}}, *base],
            {"type": "and", "args": []},
        )
    with pytest.raises(ValidationError, match="missing rows"):
        spec(
            [*base, {"name": "b", "domain": ["p"], "parents": ["a"], "cpt": {"x": [1]}}],
            {"type": "and", "args": []},
        )
    with pytest.raises(ValidationError, match="unknown parent values"):
        spec(
            [
                *base,
                {
                    "name": "b",
                    "domain": ["p"],
                    "parents": ["a"],
                    "cpt": {"x": [1], "y": [1], "z": [1]},
                },
            ],
            {"type": "and", "args": []},
        )


def test_two_parents() -> None:
    vs = [
        *coins(2),
        {
            "name": "both",
            "domain": ["yes", "no"],
            "parents": ["c1", "c2"],
            "cpt": {"H,H": [1, 0], "H,T": [0, 1], "T,H": [0, 1], "T,T": [0, 1]},
        },
    ]
    s = spec(vs, {"type": "value_eq", "var": "both", "value": "yes"})
    assert solve_exact(s).fraction == Fraction(1, 4)


# 3.5 expectation, variance, distribution ---------------------------------------


def test_expectations() -> None:
    assert solve_exact(q("E[d1]", dice=1)).fraction == Fraction(7, 2)
    assert solve_exact(q("E[d1 + d2 | d1 == 6]", dice=2)).fraction == Fraction(19, 2)
    assert solve_exact(q("Var[d1]", dice=1)).fraction == Fraction(35, 12)
    r = solve_exact(q("Dist[max(d1, d2)]", dice=2))
    assert r.kind == "distribution"
    assert r.distribution is not None
    assert dict(r.distribution)[6] == Fraction(11, 36)


def test_undefined_expectation() -> None:
    r = solve_exact(q("E[d1 | d1 > 6]", dice=1))
    assert r.status == "undefined_condition"
    assert r.value is None


def test_distribution_of_symbols() -> None:
    r = solve_exact(q("Dist[c1]", coins=1))
    assert r.distribution == [("H", Fraction(1, 2)), ("T", Fraction(1, 2))]


# 3.7 versioning ---------------------------------------------------------------------


def test_schema_version_defaults_and_migrates() -> None:
    data = {"variables": coins(1), "query": {"type": "value_eq", "var": "c1", "value": "H"}}
    assert PuzzleSpec.model_validate(data).schema_version == SCHEMA_VERSION
    assert PuzzleSpec.model_validate({**data, "schema_version": "1"}).schema_version == 1
    with pytest.raises(ValidationError):
        PuzzleSpec.model_validate({**data, "schema_version": 2})


def test_json_schema_export() -> None:
    schema = PuzzleSpec.model_json_schema()
    assert "variables" in schema["properties"]
    text = str(schema)
    for t in ("count_eq", "multiplicities", "expectation", "draws"):
        assert t in text


def test_legacy_spec_still_loads() -> None:
    legacy = {
        "variables": [{"name": "c1", "domain": ["H", "T"]}, {"name": "c2", "domain": ["H", "T"]}],
        "constraints": [
            {"type": "count_eq", "values": ["H"], "vars": ["c1", "c2"], "op": ">=", "k": 1}
        ],
        "query": {"type": "count_eq", "values": ["H"], "vars": ["c1", "c2"], "op": "==", "k": 2},
    }
    assert solve_exact(PuzzleSpec.model_validate(legacy)).fraction == Fraction(1, 3)
