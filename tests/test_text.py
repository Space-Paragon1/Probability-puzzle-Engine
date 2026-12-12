"""Phase 3.6: the text syntax parser and printer."""

from __future__ import annotations

import re
from fractions import Fraction

import pytest
from hypothesis import HealthCheck, given, settings

from ppe.core.exact import solve_exact
from ppe.dsl.schema import PuzzleSpec
from ppe.dsl.text import ParseError, expand_range, format_vars, parse_event, to_text, tokenize
from tests.helpers import q
from tests.test_properties import puzzles


@pytest.mark.parametrize(
    ("text", "node_type"),
    [
        ("P(c1 == H)", "value_eq"),
        ("P(c1 = H)", "value_eq"),
        ("P(H == c1)", "value_eq"),
        ("P(c1 in {H})", "in_set"),
        ("P(c1 != c2)", "var_cmp"),
        ("P(count(c1, c2 == H) >= 1)", "count_eq"),
        ("P(c1 == H or c2 == H)", "or"),
        ("P(c1 == H && c2 == H)", "and"),
        ("P(!(c1 == H))", "not"),
        ("P(not c1 == H)", "not"),
        ("P(c1 != H)", "not"),
    ],
)
def test_event_nodes(text: str, node_type: str) -> None:
    assert q(text, coins=2).query.type == node_type


@pytest.mark.parametrize(
    ("text", "node_type"),
    [
        ("P(d1 + d2 == 7)", "sum_eq"),
        ("P(sum(d1..d3) > 10)", "sum_eq"),
        ("P(max(d1, d2) >= 5)", "max_cmp"),
        ("P(min(d1..d3) < 2)", "min_cmp"),
        ("P(7 == d1 + d2)", "sum_eq"),
        ("P(d1 == 7)", "compare"),
        ("P(d1 + d2 == d3)", "compare"),
        ("P((d1 + d2) * 2 == 14)", "compare"),
        ("P(d1 > 3)", "compare"),
        ("P(d1 + 1 > d2)", "compare"),
    ],
)
def test_numeric_nodes(text: str, node_type: str) -> None:
    assert q(text, dice=3).query.type == node_type


def test_condition_list_and_paren_event() -> None:
    s = q("P((d1 == 1 or d2 == 1) | d1 != d2, d1 + d2 > 3)", dice=2)
    assert len(s.constraints) == 2
    assert s.query.type == "or"
    assert solve_exact(s).fraction == Fraction(2, 7)


def test_quoted_literal_and_negative_numbers() -> None:
    vs = [
        {"name": "ball", "domain": ["dark red", "blue"]},
        {"name": "x", "domain": ["-1", "0", "1"]},
    ]
    s = q("P(ball == 'dark red' and x == -1)", variables=vs)
    assert solve_exact(s).fraction == Fraction(1, 6)
    assert solve_exact(q("P(x in {-1, 0})", variables=vs)).fraction == Fraction(2, 3)


def test_value_queries() -> None:
    assert q("E[d1]", dice=1).query.type == "expectation"
    assert q("Var[d1 | d1 > 2]", dice=1).query.type == "variance"
    assert q("Dist[d1]", dice=1).query.type == "distribution"
    assert q("PMF[d1 + d2]", dice=2).query.type == "distribution"
    assert q("E[I(d1 == 6) + I(d2 == 6)]", dice=2).query.type == "expectation"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("d1 == 1", "a query starts with"),
        ("P(d1 == 1", "expected ')'"),
        ("P(d1 == 1))", "unexpected ')'"),
        ("P(d1)", "comparison operator"),
        ("P(d1 == 1 ^ 2)", "unexpected character"),
        ("P(foo(d1) == 1)", "unknown function"),
        ("P(d1 in {1} and 3 in {1})", "needs a variable"),
        ("P(sum(d1..x2) == 3)", "cannot expand"),
        ("P(sum(d3..d1) == 3)", "bad range"),
        ("P(run(x, d1..d2))", "expected an integer"),
        ("P(sum(1) == 3)", "expected a variable"),
        ("E[", "expected"),
    ],
)
def test_parse_errors(text: str, message: str) -> None:
    with pytest.raises(ParseError, match=re.escape(message)):
        q(text, dice=3)


def test_parse_error_points_at_position() -> None:
    with pytest.raises(ParseError) as info:
        q("P(d1 == 1 ^ 2)", dice=1)
    assert info.value.pos == 10


def test_tokenize_and_ranges() -> None:
    assert [t.text for t in tokenize("P(a..b)")][:5] == ["P", "(", "a", "..", "b"]
    assert expand_range("x1", "x3") == ["x1", "x2", "x3"]
    assert format_vars(["d1", "d2", "d3", "d5"]) == "d1..d3, d5"
    assert format_vars(["a", "b"]) == "a, b"


def test_parse_event_helper() -> None:
    e = parse_event("d1 > d2 and d1 == 3", ["d1", "d2"])
    assert e.type == "and"


def test_printer_round_trip_examples() -> None:
    for text in [
        "P(d1 + d2 == 7 | d1 != d2)",
        "E[max(d1, d2)]",
        "Var[d1 + d2 + d3 | d1 > 2]",
        "P(count(d1..d3 == 6) >= 1 | sum(d1..d4) <= 10)",
        "P(all_distinct(d1..d4) or increasing(d1, d2))",
        "Dist[abs(d1 - d2)]",
        "P(not (d1 == 1 or d2 == 1) and d3 in {1, 2})",
    ]:
        spec = q(text, dice=4)
        again = q(to_text(spec), dice=4)
        assert solve_exact(again).fraction == solve_exact(spec).fraction, text
        assert to_text(again) == to_text(spec)


@settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(puzzles())
def test_printer_round_trip_property(spec: PuzzleSpec) -> None:
    """to_text → parse gives an equivalent puzzle."""
    names = [v.model_dump(mode="json", exclude_none=True) for v in spec.variables]
    again = q(to_text(spec), variables=names)
    assert solve_exact(again).fraction == solve_exact(spec).fraction
