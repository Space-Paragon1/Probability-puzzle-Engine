"""Continuous distributions solved by discretisation, against closed forms."""

from __future__ import annotations

import math
from typing import Any

import pytest
from pydantic import ValidationError

from ppe.continuous import ContinuousSpec, _beta_cdf, solve_continuous
from ppe.core.result import SolverError

U = {"dist": "uniform"}
N01 = {"dist": "normal"}


def _solve(variables: dict[str, Any], query: str, **kw: Any) -> Any:
    return solve_continuous(ContinuousSpec(variables=variables, query=query, **kw))


@pytest.mark.parametrize(
    ("variables", "query", "exact"),
    [
        ({"x": U, "y": U}, "P(x + y < 1)", 0.5),
        ({"x": U, "y": U}, "E(max(x, y))", 2 / 3),
        ({"x": U, "y": U}, "E(x * y)", 0.25),
        ({"x": U, "y": U}, "P(x**2 + y**2 < 1)", math.pi / 4),
        ({"x": U, "y": U}, "P(x > 0.5 | x + y < 1)", 0.25),
        ({"x": U, "y": U}, "E(abs(x - y))", 1 / 3),
        ({"x": U, "y": U, "z": U}, "P(x < y < z)", 1 / 6),
        ({"x": U, "y": U}, "P(x < 0.5 or y < 0.5)", 0.75),
        ({"x": U, "y": U}, "P(not (x < 0.5) and y >= 0.5)", 0.25),
        ({"x": N01}, "P(x < 1)", 0.5 * (1 + math.erf(1 / math.sqrt(2)))),
        ({"x": N01, "y": N01}, "P(x > y + 1)", 0.5 * (1 - math.erf(0.5))),
        ({"x": {"dist": "exponential", "rate": 2}}, "P(x < 1)", 1 - math.exp(-2)),
        ({"x": {"dist": "beta", "a": 2, "b": 3}}, "E(x)", 0.4),
        ({"x": {"dist": "triangular", "low": 0, "mode": 1, "high": 1}}, "E(x)", 2 / 3),
        ({"x": {"dist": "uniform", "low": 1, "high": 3}}, "E(sqrt(x) * exp(0) + log(1))", None),
    ],
)
def test_matches_closed_forms(variables: dict[str, Any], query: str, exact: float | None) -> None:
    r = _solve(variables, query)
    if exact is None:  # E[sqrt(U(1,3))] = (3^1.5 - 1) / 3
        exact = (3**1.5 - 1) / 3
    assert abs(r.estimate - exact) <= max(r.error_estimate, 1e-9) + 1e-6
    assert r.error_estimate < 1e-2
    assert r.kind == ("probability" if query.startswith("P") else "expectation")


def test_bins_and_grid_size() -> None:
    r = _solve({"x": U, "y": U}, "P(x < y)", bins=40)
    assert r.bins == 40
    assert r.grid_points == 1600
    one = _solve({"x": U}, "P(x < 0.3)")
    assert one.bins == 65_536


def test_beta_cdf() -> None:
    assert _beta_cdf(0.5, 2, 3) == pytest.approx(0.6875)
    assert _beta_cdf(0.9, 2, 3) == pytest.approx(1 - 0.1**3 * (1 + 3 * 0.9), abs=1e-12)
    assert _beta_cdf(0, 2, 3) == 0
    assert _beta_cdf(1, 2, 3) == 1


def test_truncated_normal_bounds() -> None:
    r = _solve({"x": {"dist": "normal", "mean": 0, "sd": 1, "low": 0, "high": 5}}, "P(x < 0)")
    assert r.estimate == 0


@pytest.mark.parametrize(
    ("variables", "query", "message"),
    [
        ({"x": U}, "x < 1", r"P\(event\)"),
        ({"x": U}, "P(q < 1)", "unknown name 'q'"),
        ({"x": U}, "P(__import__('os'))", "can be called"),
        ({"x": U}, "P(x.real < 1)", "Attribute"),
        ({"x": U}, "P(x < 'a')", "numeric"),
        ({"x": U}, "P(x // 2 < 1)", r"\+ - \* /"),
        ({"x": U}, "P(x in (1, 2))", "comparisons"),
        ({"x": U}, "P(x <)", "cannot parse"),
        ({"x": U}, "P(min(x=1) < 1)", "can be called"),
        ({"max": U}, "P(max < 1)", "valid variable name"),
        ({"x": {"dist": "uniform", "low": 1, "high": 1}}, "P(x < 1)", "low < high"),
        ({"x": {"dist": "triangular", "low": 0, "mode": 2, "high": 1}}, "P(x < 1)", "mode"),
        ({"x": {"dist": "gamma"}}, "P(x < 1)", "dist"),
    ],
)
def test_invalid_specs(variables: dict[str, Any], query: str, message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        ContinuousSpec(variables=variables, query=query)


def test_solver_errors() -> None:
    with pytest.raises(SolverError) as info:
        _solve({"x": U}, "P(x < 1 | x > 2)")
    assert info.value.code == "undefined"
    with pytest.raises(SolverError) as info:
        _solve({"x": U}, "E(1 / (x - x))")
    assert info.value.code == "undefined"
    with pytest.raises(SolverError) as info:
        _solve({"x": U, "y": U, "z": U}, "P(x < y)", bins=4000)
    assert info.value.code == "too_large"
    with pytest.raises(ValueError, match="at least one"):
        _solve({"x": U}, "E(min())")
