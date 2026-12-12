"""Phase 5: non-triviality, difficulty, families, rendering and deduplication."""

from __future__ import annotations

import pytest

from ppe.core.exact import solve_exact
from ppe.generate import FAMILIES, generate, generate_batch
from ppe.generate.coin_puzzles import generate_coin_puzzle
from ppe.generate.dice_puzzles import generate_dice_puzzle
from ppe.generate.quality import (
    EASY_MAX,
    MEDIUM_MAX,
    canonical_key,
    difficulty,
    tier_for,
    triviality,
)
from ppe.generate.render import render_question
from ppe.library import GOLDEN
from ppe.solve import naive_result
from tests.helpers import coins, q, spec


def _trivial_rate(specs: list) -> float:  # type: ignore[type-arg]
    bad = sum(triviality(s, solve_exact(s)) is not None for s in specs)
    return bad / len(specs)


def test_legacy_coin_generator_is_rarely_trivial() -> None:
    # The audit measured 36% trivial for 4 coins over 500 seeds.
    assert _trivial_rate([generate_coin_puzzle(4, rng_seed=s) for s in range(500)]) < 0.01


def test_legacy_dice_generator_is_rarely_trivial() -> None:
    # The audit measured 17% trivial for 2d6 over 300 seeds.
    assert _trivial_rate([generate_dice_puzzle(2, 6, rng_seed=s) for s in range(300)]) < 0.01


def test_legacy_generator_limits() -> None:
    with pytest.raises(ValueError, match="n_coins"):
        generate_coin_puzzle(0)
    with pytest.raises(ValueError, match="dice"):
        generate_dice_puzzle(11, 6)
    # A single coin can only make trivial puzzles; the generator still returns one.
    assert generate_coin_puzzle(1, rng_seed=1).variables


@pytest.mark.parametrize("family", sorted(FAMILIES))
def test_family_puzzles_are_never_trivial(family: str) -> None:
    for seed in range(15):
        g = generate(family, seed=seed)
        assert triviality(g.spec, g.result) is None
        assert g.question.endswith("?")
        assert g.family == family


@pytest.mark.parametrize("tier", ["easy", "medium", "hard"])
def test_requested_tier_is_usually_met(tier: str) -> None:
    hits = sum(generate("any", difficulty=tier, seed=s).difficulty.tier == tier for s in range(30))  # type: ignore[arg-type]
    assert hits >= 27


def test_unknown_family() -> None:
    with pytest.raises(ValueError, match="unknown family"):
        generate("poker")


def test_triviality_reasons() -> None:
    def reason(s):  # type: ignore[no-untyped-def]
        return triviality(s, solve_exact(s))

    assert "exactly 1" in reason(q("P(c1 == H | c1 == H)", coins=1))
    assert "exactly 0" in reason(q("P(c1 == T | c1 == H)", coins=2))
    assert "always true" in reason(q("P(c1 == H | count(c1, c2 == H) >= 0)", coins=2))
    assert "removes no state" in reason(q("P(c1 == H | c2 == H, count(c1, c2 == H) >= 1)", coins=2))
    assert "impossible" in reason(q("P(c1 == H | c1 == H, c1 == T)", coins=1))
    assert "variance is zero" in reason(q("Var[d1 | d1 == 3]", dice=1))
    assert reason(q("P(count(c1, c2 == H) == 2 | count(c1, c2 == H) >= 1)", coins=2)) is None


def test_difficulty_tiers_split_the_golden_suite() -> None:
    tiers = []
    for g in GOLDEN:
        s = g.spec()
        tiers.append(difficulty(s, solve_exact(s), naive_result(s)).tier)
    n = len(tiers)
    for t in ("easy", "medium", "hard"):
        assert n / 6 <= tiers.count(t) <= n / 2, (t, tiers.count(t))


def test_difficulty_orders_classics() -> None:
    def score(pid: str) -> float:
        from ppe.library import get

        s = get(pid).spec()
        return difficulty(s, solve_exact(s), naive_result(s)).score

    assert score("dice-sum-7") < score("monty-hall") < score("boy-born-tuesday")
    assert score("boy-girl-older") < score("boy-girl-at-least-one")


def test_tier_boundaries() -> None:
    assert tier_for(0) == "easy"
    assert tier_for(EASY_MAX) == "easy"
    assert tier_for(MEDIUM_MAX) == "medium"
    assert tier_for(MEDIUM_MAX + 0.01) == "hard"


def test_trap_score() -> None:
    s = q("P(count(c1, c2 == H) == 2 | count(c1, c2 == H) >= 1)", coins=2)
    d = difficulty(s, solve_exact(s), naive_result(s))
    assert d.naive == "1/4"
    assert d.trap == pytest.approx(1 / 12, abs=1e-4)
    assert set(d.to_dict()) >= {"score", "tier", "trap", "features"}


# 5.4 rendering ------------------------------------------------------------------


def test_render_two_coins() -> None:
    s = q("P(count(c1, c2 == H) == 2 | count(c1, c2 == H) >= 1)", coins=2)
    assert render_question(s) == (
        "Two fair coins are flipped (c1, c2). Given that at least one of the coins shows "
        "heads, what is the probability that both coins show heads?"
    )


@pytest.mark.parametrize(
    ("text", "kw", "fragment"),
    [
        ("P(d1 + d2 == 7)", {"dice": 2}, "Two fair 6-sided dice are rolled"),
        ("P(d1 + d2 == 7)", {"dice": 2}, "the sum of the dice is 7"),
        ("E[max(d1, d2)]", {"dice": 2}, "expected value of max(d1, d2)"),
        ("Var[d1]", {"dice": 1}, "variance of d1"),
        ("Dist[d1]", {"dice": 1}, "distribution of d1"),
        ("P(all_distinct(d1..d3))", {"dice": 3}, "are all different"),
        ("P(increasing(d1..d3))", {"dice": 3}, "d1 < d2 < d3"),
        ("P(nondecreasing(d1..d3))", {"dice": 3}, "d1 ≤ d2 ≤ d3"),
        ("P(run(3, c1..c5 == H))", {"coins": 5}, "three heads in a row"),
        ("P(run(3, c1..c5))", {"coins": 5}, "consecutive values"),
        ("P(max(d1, d2) >= 5)", {"dice": 2}, "the highest of the dice is at least 5"),
        ("P(min(d1, d2) < 2)", {"dice": 2}, "the lowest of the dice is less than 2"),
        ("P(d1 > d2)", {"dice": 2}, "d1 is greater than d2"),
        ("P(d1 == d2)", {"dice": 2}, "d1 equals d2"),
        ("P(d1 in {1, 2})", {"dice": 1}, "d1 is one of 1, 2"),
        ("P(count(c1..c3 == H) == 0)", {"coins": 3}, "none of the coins shows heads"),
        ("P(count(c1..c3 == H) == 3)", {"coins": 3}, "all three coins show heads"),
        ("P(count(c1..c3 == H) > 1)", {"coins": 3}, "more than one of the coins show heads"),
        ("P(not (c1 == H))", {"coins": 1}, "it is not the case that c1 shows heads"),
        ("P(c1 == H or c2 == T)", {"coins": 2}, "c1 shows heads or c2 shows tails"),
        ("P(d1 * d2 == 6)", {"dice": 2}, "d1 * d2 = 6"),
        ("P(true)", {"coins": 1}, "anything happens"),
        ("P(false)", {"coins": 1}, "nothing happens"),
        ("P(multiplicities(d1..d3) == [2, 1])", {"dice": 3}, "pattern 2+1"),
    ],
)
def test_render_fragments(text: str, kw: dict[str, int], fragment: str) -> None:
    assert fragment in render_question(q(text, **kw))


def test_render_weighted_and_dependent_and_draws() -> None:
    from ppe.library import get

    assert "lands heads with probability 3/4" in render_question(
        q("P(c1 == H)", variables=[{"name": "c1", "domain": ["H", "T"], "weights": [3, 1]}])
    )
    assert "loaded die" in render_question(get("loaded-die").spec())
    monty = render_question(get("monty-hall").spec())
    assert "host depends on car" in monty
    assert "if car is 2, host is always 3" in monty
    assert "drawn without replacement from 52" in render_question(get("two-aces").spec())
    assert "exactly one pair" in render_question(get("poker-one-pair").spec())
    assert "recorded in order" in render_question(
        q("P(b1 == r)", draws=[{"name": "b", "population": {"r": 1, "g": 1}, "n": 2}])
    )
    generic = render_question(
        q("P(x == a)", variables=[{"name": "x", "domain": ["a", "b"], "weights": [1, 2]}])
    )
    assert "with probabilities a: 1/3, b: 2/3" in generic
    assert "chosen uniformly" in render_question(
        q("P(x == a)", variables=[{"name": "x", "domain": ["a", "b"]}])
    )


# 5.5 canonical form and deduplication -------------------------------------------------


def test_canonical_key_ignores_renaming_and_order() -> None:
    a = spec(
        coins(2),
        {"type": "count_eq", "values": ["H"], "vars": ["c1", "c2"], "op": "==", "k": 2},
        {"type": "value_eq", "var": "c1", "value": "H"},
        {"type": "count_eq", "values": ["H"], "vars": ["c2", "c1"], "op": ">=", "k": 1},
    )
    renamed = [{"name": "x", "domain": ["H", "T"]}, {"name": "y", "domain": ["H", "T"]}]
    b = spec(
        renamed,
        {"type": "count_eq", "values": ["H"], "vars": ["y", "x"], "op": "==", "k": 2},
        {"type": "count_eq", "values": ["H"], "vars": ["x", "y"], "op": ">=", "k": 1},
        {"type": "value_eq", "var": "x", "value": "H"},
    )
    assert canonical_key(a) == canonical_key(b)
    c = spec(coins(2), {"type": "value_eq", "var": "c2", "value": "H"})
    d = spec(coins(2), {"type": "value_eq", "var": "c1", "value": "H"})
    assert canonical_key(c) != canonical_key(d)


def test_canonical_key_with_draws_and_parents() -> None:
    from ppe.library import get

    assert canonical_key(get("two-aces").spec()) != canonical_key(get("monty-hall").spec())


def test_batches_have_no_duplicates() -> None:
    batch = list(generate_batch("coins", 40, difficulty="easy", seed=7))
    keys = [g.key for g in batch]
    assert len(keys) == len(set(keys)) == 40


def test_generated_puzzle_serialises() -> None:
    d = generate("bayes", seed=5).to_dict()
    assert {"question", "text", "answer", "difficulty", "spec", "key"} <= set(d)
