"""Phase 6.1 and 6.2: structured explanations and the common wrong answer."""

from __future__ import annotations

from ppe import explain
from ppe.core.exact import solve_exact
from ppe.core.explanation import build_explanation
from ppe.library import get
from tests.helpers import q


def kinds(ex) -> list[str]:  # type: ignore[no-untyped-def]
    return [s.kind for s in ex.steps]


def test_steps_for_a_conditional_puzzle() -> None:
    ex = explain(q("P(count(c1, c2 == H) == 2 | count(c1, c2 == H) >= 1)", coins=2))
    assert kinds(ex) == [
        "variables",
        "sample_space",
        "condition",
        "query",
        "bayes",
        "result",
        "trap",
    ]
    assert ex.answer == "1/3"
    assert ex.answer_float == 1 / 3
    bayes = ex.steps[4]
    assert r"\frac{P(Q \cap G)}{P(G)}" in bayes.latex
    assert "\\frac{1}{3}" in bayes.latex


def test_trap_names_the_naive_answer() -> None:
    ex = explain(get("monty-hall").spec())
    trap = ex.steps[-1]
    assert trap.kind == "trap"
    assert "1/3" in trap.text  # P(car == 2) ignoring the host
    assert trap.data["naive"] == "1/3"


def test_no_trap_when_condition_barely_matters() -> None:
    ex = explain(q("P(d1 == 6 | d2 == 6)", dice=2))
    assert "trap" not in kinds(ex)


def test_dp_explanation_shows_the_recurrence() -> None:
    ex = explain(q("P(sum(d1..d40) >= 150)", dice=40))
    rec = next(s for s in ex.steps if s.kind == "recurrence")
    assert "f_i(s)" in rec.text
    assert "f_{i-1}" in rec.latex


def test_expectation_variance_distribution_and_undefined() -> None:
    e = explain(q("E[max(d1, d2)]", dice=2))
    assert e.answer == "161/36"
    assert "E[X] = Σ x" in e.steps[-1].text
    v = explain(q("Var[d1]", dice=1))
    assert "Var[X] = E[X²]" in v.steps[-1].text
    d = explain(q("Dist[d1 + d2]", dice=2))
    assert "P(X = 7) = 1/6" in d.steps[-1].text
    u = explain(q("P(d1 == 1 | d1 > 6)", dice=1))
    assert u.answer is None
    assert "undefined" in u.steps[-1].text


def test_variables_step_describes_weights_parents_and_draws() -> None:
    text = explain(get("disease-test").spec()).to_text()
    assert "weights: 1/1000, 999/1000" in text
    assert "depends on sick" in text
    text = explain(get("two-aces").spec()).to_text()
    assert "5 draws without replacement from 52 items" in text


def test_markdown_and_dict_rendering() -> None:
    ex = explain(get("two-coins").spec())
    md = ex.to_markdown()
    assert md.startswith("**1. Variables.**")
    assert "$$" in md
    d = ex.to_dict()
    assert d["answer"] == "1/3"
    assert d["steps"][0]["kind"] == "variables"


def test_weighted_result_mentions_masses() -> None:
    s = get("biased-coins-both-heads").spec()
    text = build_explanation(s, solve_exact(s)).to_text()
    assert "P(Q and G) = 9/16" in text
    assert "[weighted]" in text
