"""Phase 2.7: the golden suite. Every classic puzzle must give its published answer,
with every applicable exact method, and Monte Carlo must agree with it."""

from __future__ import annotations

import pytest

from ppe.core.exact import solve_exact
from ppe.core.monte_carlo import solve_monte_carlo
from ppe.core.result import SolverError
from ppe.library import GOLDEN, GoldenPuzzle, get

IDS = [g.id for g in GOLDEN]


def test_suite_size_and_unique_ids() -> None:
    assert len(GOLDEN) >= 30
    assert len(set(IDS)) == len(IDS)


@pytest.mark.parametrize("g", GOLDEN, ids=IDS)
def test_golden_answer(g: GoldenPuzzle) -> None:
    r = solve_exact(g.spec())
    assert r.status == "ok"
    assert r.fraction == g.fraction, f"{g.id}: got {r.fraction}, expected {g.answer}"


@pytest.mark.parametrize("g", GOLDEN, ids=IDS)
def test_golden_every_method_agrees(g: GoldenPuzzle) -> None:
    spec = g.spec()
    answers = {}
    for method in ("enumeration", "symmetry", "dp"):
        try:
            answers[method] = solve_exact(spec, method=method).fraction  # type: ignore[arg-type]
        except SolverError:
            continue
    assert answers, "no exact method applies"
    assert set(answers.values()) == {g.fraction}, answers


@pytest.mark.parametrize(
    "g", [g for g in GOLDEN if g.spec().query_kind == "probability"], ids=lambda g: g.id
)
def test_golden_monte_carlo_interval_contains_answer(g: GoldenPuzzle) -> None:
    r = solve_monte_carlo(g.spec(), n_samples=20_000, confidence=0.999, seed=12345)
    assert r.confidence_interval is not None
    lo, hi = r.confidence_interval
    assert lo <= float(g.fraction) <= hi


def test_library_entries_serialise() -> None:
    d = get("monty-hall").to_dict()
    assert d["answer"] == "2/3"
    assert d["spec"]["query"]["type"] == "value_eq"
