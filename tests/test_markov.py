"""Absorbing Markov chains and pattern-waiting puzzles, against known results."""

from __future__ import annotations

from fractions import Fraction

import pytest
from pydantic import ValidationError

from ppe.core.result import SolverError
from ppe.markov import ChainSpec, PatternSpec, solve_markov


@pytest.mark.parametrize(
    ("pattern", "steps"),
    [("H", "2"), ("HH", "6"), ("HT", "4"), ("HHH", "14"), ("HTH", "10"), ("HHT", "8")],
)
def test_expected_wait_for_a_coin_pattern(pattern: str, steps: str) -> None:
    r = solve_markov(PatternSpec(patterns=[pattern]))
    assert r.expected_steps == steps
    assert r.absorption == {pattern: "1"}


@pytest.mark.parametrize(
    ("a", "b", "p_a"),
    [("HHT", "HTH", "2/3"), ("THH", "HHH", "7/8"), ("HTT", "TTH", "3/4"), ("HH", "TH", "1/4")],
)
def test_penney_game(a: str, b: str, p_a: str) -> None:
    r = solve_markov(PatternSpec(patterns=[a, b]))
    assert r.absorption[a] == p_a
    assert Fraction(r.absorption[a]) + Fraction(r.absorption[b]) == 1


def test_die_and_biased_coin() -> None:
    die = PatternSpec(alphabet={str(i): 1 for i in range(1, 7)}, patterns=["66"])
    assert solve_markov(die).expected_steps == "42"
    biased = PatternSpec(alphabet={"H": "2/3", "T": "1/3"}, patterns=["H"])
    assert solve_markov(biased).expected_steps == "3/2"


def test_gamblers_ruin_and_equations() -> None:
    chain = ChainSpec(
        transitions={"1": {"0": 1, "2": 1}, "2": {"1": 1, "3": 1}, "3": {"2": 1, "4": 1}},
        start="2",
    )
    r = solve_markov(chain)
    assert r.absorption == {"0": "1/2", "4": "1/2"}
    assert r.expected_steps == "4"
    assert r.transient_states == ["2", "1", "3"]
    assert r.equations[0] == "E[2] = 1 + 1/2·E[1] + 1/2·E[3]"


def test_start_absorbing_and_self_loops() -> None:
    r = solve_markov(ChainSpec(transitions={"done": {"done": 1}}, start="done"))
    assert r.expected_steps == "0"
    assert r.absorption == {"done": "1"}
    # A lazy walk: stays put half the time.
    lazy = ChainSpec(transitions={"a": {"a": 1, "b": 1}}, start="a")
    assert solve_markov(lazy).expected_steps == "2"


@pytest.mark.parametrize(
    ("chain", "code"),
    [
        ({"transitions": {"a": {"b": 1}, "b": {"a": 1}}, "start": "a"}, "never_absorbed"),
        (
            {"transitions": {"a": {"b": 1, "end": 1}, "b": {"c": 1}, "c": {"b": 1}}, "start": "a"},
            "never_absorbed",
        ),
    ],
)
def test_chains_that_never_finish(chain: dict[str, object], code: str) -> None:
    with pytest.raises(SolverError) as info:
        solve_markov(ChainSpec.model_validate(chain))
    assert info.value.code == code


@pytest.mark.parametrize(
    ("spec", "message"),
    [
        ({"transitions": {"a": {"b": -1}}, "start": "a"}, "negative"),
        ({"transitions": {"a": {"b": 0}}, "start": "a"}, "weight 0"),
        ({"transitions": {"a": {"b": 1}}, "start": "z"}, "not a state"),
        ({"transitions": {"": {"b": 1}}, "start": "b"}, "empty"),
    ],
)
def test_invalid_chains(spec: dict[str, object], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        ChainSpec.model_validate(spec)


@pytest.mark.parametrize(
    ("spec", "message"),
    [
        ({"patterns": ["HX"]}, "not in the alphabet"),
        ({"patterns": ["H", "HT"]}, "contains"),
        ({"patterns": ["HT", "HT"]}, "distinct"),
        ({"patterns": [""]}, "1 to 64"),
        ({"alphabet": {"H": 1}, "patterns": ["H"]}, "two symbols"),
        ({"alphabet": {"HH": 1, "T": 1}, "patterns": ["T"]}, "single characters"),
        ({"alphabet": {"H": 0, "T": 1}, "patterns": ["T"]}, "positive weight"),
    ],
)
def test_invalid_pattern_puzzles(spec: dict[str, object], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        PatternSpec.model_validate(spec)


def test_too_many_states(monkeypatch: pytest.MonkeyPatch) -> None:
    import ppe.markov as markov

    spec = PatternSpec(patterns=["HTHTHTHT"])
    monkeypatch.setattr(markov, "MAX_MARKOV_STATES", 3)
    with pytest.raises(SolverError) as info:
        solve_markov(spec)
    assert info.value.code == "too_large"
