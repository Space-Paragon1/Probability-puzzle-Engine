"""The golden puzzle library: classic problems with known, published answers.

Each entry is written with the text syntax and compiled to a
:class:`~ppe.dsl.schema.PuzzleSpec`. The suite serves three purposes: regression tests
(every answer is checked exactly), the puzzle library in the UI, and calibration of
the difficulty score.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
from functools import cache
from typing import Any

from ppe.dsl.schema import PuzzleSpec
from ppe.dsl.text import apply_query

D6 = [str(i) for i in range(1, 7)]
RANKS = ["A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"]
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def coins(n: int, prefix: str = "c") -> list[dict[str, Any]]:
    return [{"name": f"{prefix}{i}", "domain": ["H", "T"]} for i in range(1, n + 1)]


def dice(n: int, sides: int = 6, prefix: str = "d") -> list[dict[str, Any]]:
    dom = [str(i) for i in range(1, sides + 1)]
    return [{"name": f"{prefix}{i}", "domain": dom} for i in range(1, n + 1)]


@dataclass(frozen=True)
class GoldenPuzzle:
    id: str
    title: str
    question: str
    query: str
    answer: str  # exact fraction, e.g. "1/3"
    variables: list[dict[str, Any]] = field(default_factory=list)
    draws: list[dict[str, Any]] = field(default_factory=list)
    tags: tuple[str, ...] = ()
    source: str = ""
    notes: str = ""

    @property
    def fraction(self) -> Fraction:
        return Fraction(self.answer)

    def spec(self) -> PuzzleSpec:
        return _compile(self.id)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "question": self.question,
            "query": self.query,
            "answer": self.answer,
            "tags": list(self.tags),
            "source": self.source,
            "notes": self.notes,
            "spec": self.spec().model_dump(mode="json", exclude_none=True),
        }


def _monty() -> list[dict[str, Any]]:
    # The contestant picks door 1; the host opens a goat door other than door 1.
    return [
        {"name": "car", "domain": ["1", "2", "3"]},
        {
            "name": "host",
            "domain": ["2", "3"],
            "parents": ["car"],
            "cpt": {"1": [1, 1], "2": [0, 1], "3": [1, 0]},
        },
    ]


def _coin_box(flips: int) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = [{"name": "coin", "domain": ["fair1", "fair2", "double"]}]
    cpt = {"fair1": [1, 1], "fair2": [1, 1], "double": [1, 0]}
    for i in range(1, flips + 1):
        out.append({"name": f"f{i}", "domain": ["H", "T"], "parents": ["coin"], "cpt": cpt})
    return out


def _children(with_day: bool) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = [
        {"name": "s1", "domain": ["B", "G"]},
        {"name": "s2", "domain": ["B", "G"]},
    ]
    if with_day:
        out += [{"name": "day1", "domain": DAYS}, {"name": "day2", "domain": DAYS}]
    return out


_DECK_RANKS = {"name": "c", "population": dict.fromkeys(RANKS, 4), "n": 5, "ordered": False}
_DECK_SUITS = {"name": "c", "population": dict.fromkeys("SHDC", 13), "n": 5, "ordered": False}

GOLDEN: list[GoldenPuzzle] = [
    GoldenPuzzle(
        "two-coins",
        "Two coins, at least one head",
        "Two fair coins are flipped. At least one shows heads. What is the probability "
        "that both do?",
        "P(count(c1, c2 == H) == 2 | count(c1, c2 == H) >= 1)",
        "1/3",
        coins(2),
        tags=("coins", "conditional", "classic"),
    ),
    GoldenPuzzle(
        "boy-girl-at-least-one",
        "Two children, at least one boy",
        "A family has two children, and at least one is a boy. What is the probability "
        "that both are boys?",
        "P(s1 == B and s2 == B | s1 == B or s2 == B)",
        "1/3",
        _children(False),
        tags=("children", "conditional", "paradox"),
        source="Martin Gardner, Scientific American (1959)",
    ),
    GoldenPuzzle(
        "boy-girl-older",
        "Two children, the older is a girl",
        "A family has two children. The older one is a girl. What is the probability "
        "that both are girls?",
        "P(s2 == G | s1 == G)",
        "1/2",
        _children(False),
        tags=("children", "conditional"),
        source="Martin Gardner, Scientific American (1959)",
    ),
    GoldenPuzzle(
        "boy-born-tuesday",
        "A boy born on a Tuesday",
        "A family has two children. At least one is a boy born on a Tuesday. What is "
        "the probability that both are boys?",
        "P(s1 == B and s2 == B | (s1 == B and day1 == Tue) or (s2 == B and day2 == Tue))",
        "13/27",
        _children(True),
        tags=("children", "conditional", "paradox"),
        source="Gary Foshee, Gathering 4 Gardner (2010)",
    ),
    GoldenPuzzle(
        "monty-hall",
        "Monty Hall",
        "You pick door 1. The host, who knows where the car is, opens door 3 to show a "
        "goat. What is the probability that the car is behind door 2?",
        "P(car == 2 | host == 3)",
        "2/3",
        _monty(),
        tags=("bayes", "paradox", "classic"),
        source="Steve Selvin, The American Statistician (1975)",
    ),
    GoldenPuzzle(
        "two-headed-coin",
        "The two-headed coin",
        "One of three coins has heads on both sides. You pick a coin at random, flip it "
        "and see heads. What is the probability that it is the two-headed coin?",
        "P(coin == double | f1 == H)",
        "1/2",
        _coin_box(1),
        tags=("bayes", "coins"),
    ),
    GoldenPuzzle(
        "two-headed-coin-twice",
        "The two-headed coin, two heads",
        "One of three coins has heads on both sides. You pick one at random and flip it "
        "twice: heads both times. What is the probability that it is the two-headed coin?",
        "P(coin == double | f1 == H, f2 == H)",
        "2/3",
        _coin_box(2),
        tags=("bayes", "coins"),
    ),
    GoldenPuzzle(
        "disease-test",
        "Base rate: the rare disease",
        "A disease affects 1 in 1,000 people. A test detects it 99% of the time and has a "
        "5% false-positive rate. Someone tests positive. What is the probability they have "
        "the disease?",
        "P(sick == yes | test == pos)",
        "11/566",
        [
            {"name": "sick", "domain": ["yes", "no"], "weights": ["1/1000", "999/1000"]},
            {
                "name": "test",
                "domain": ["pos", "neg"],
                "parents": ["sick"],
                "cpt": {"yes": ["99/100", "1/100"], "no": ["5/100", "95/100"]},
            },
        ],
        tags=("bayes", "base-rate"),
        source="Casscells, Schoenberger and Graboys, NEJM (1978)",
    ),
    GoldenPuzzle(
        "bertrand-box",
        "Bertrand's box",
        "Three boxes hold two gold coins, two silver coins, and one of each. You pick a box "
        "and draw a coin: it is gold. What is the probability that the other coin in the "
        "box is gold too?",
        "P(box == GG | coin == G)",
        "2/3",
        [
            {"name": "box", "domain": ["GG", "SS", "GS"]},
            {
                "name": "coin",
                "domain": ["G", "S"],
                "parents": ["box"],
                "cpt": {"GG": [1, 0], "SS": [0, 1], "GS": [1, 1]},
            },
        ],
        tags=("bayes", "paradox", "classic"),
        source="Joseph Bertrand, Calcul des probabilités (1889)",
    ),
    GoldenPuzzle(
        "dice-sum-7",
        "Two dice sum to 7",
        "Two fair dice are rolled. What is the probability that they sum to 7?",
        "P(d1 + d2 == 7)",
        "1/6",
        dice(2),
        tags=("dice",),
    ),
    GoldenPuzzle(
        "dice-sum-7-distinct",
        "Sum of 7 given different faces",
        "Two fair dice show different faces. What is the probability that they sum to 7?",
        "P(d1 + d2 == 7 | d1 != d2)",
        "1/5",
        dice(2),
        tags=("dice", "conditional"),
    ),
    GoldenPuzzle(
        "dice-sum-8-doubles",
        "Sum of 8 given doubles",
        "Two fair dice show the same face. What is the probability that they sum to 8?",
        "P(d1 + d2 == 8 | d1 == d2)",
        "1/6",
        dice(2),
        tags=("dice", "conditional"),
    ),
    GoldenPuzzle(
        "3d6-sum-10",
        "Three dice sum to 10",
        "Three fair dice are rolled. What is the probability that they sum to 10?",
        "P(d1 + d2 + d3 == 10)",
        "1/8",
        dice(3),
        tags=("dice", "classic"),
        source="Galileo, Sopra le scoperte dei dadi (c. 1620)",
    ),
    GoldenPuzzle(
        "3d6-sum-9",
        "Three dice sum to 9",
        "Three fair dice are rolled. What is the probability that they sum to 9?",
        "P(d1 + d2 + d3 == 9)",
        "25/216",
        dice(3),
        tags=("dice", "classic"),
        source="Galileo, Sopra le scoperte dei dadi (c. 1620)",
    ),
    GoldenPuzzle(
        "de-mere-one-six",
        "De Méré: a six in four rolls",
        "A fair die is rolled four times. What is the probability of at least one six?",
        "P(count(d1..d4 == 6) >= 1)",
        "671/1296",
        dice(4),
        tags=("dice", "classic"),
        source="Pascal–Fermat correspondence (1654)",
    ),
    GoldenPuzzle(
        "de-mere-double-six",
        "De Méré: a double six in 24 rolls",
        "A pair of dice is rolled 24 times. What is the probability of at least one double "
        "six?",
        "P(count(r1..r24 == 66) >= 1)",
        str(1 - Fraction(35, 36) ** 24),
        [{"name": f"r{i}", "domain": ["66", "other"], "weights": [1, 35]} for i in range(1, 25)],
        tags=("dice", "classic"),
        source="Pascal–Fermat correspondence (1654)",
        notes="Each roll of the pair is one variable: a double six with probability 1/36.",
    ),
    GoldenPuzzle(
        "max-three-dice-6",
        "The highest of three dice is a six",
        "Three fair dice are rolled. What is the probability that the highest shows 6?",
        "P(max(d1, d2, d3) == 6)",
        "91/216",
        dice(3),
        tags=("dice", "order-statistics"),
    ),
    GoldenPuzzle(
        "three-dice-increasing",
        "Three dice in increasing order",
        "Three fair dice are rolled one after another. What is the probability that each "
        "is strictly higher than the one before?",
        "P(increasing(d1, d2, d3))",
        "5/54",
        dice(3),
        tags=("dice", "order"),
    ),
    GoldenPuzzle(
        "expected-max-two-dice",
        "Expected maximum of two dice",
        "Two fair dice are rolled. What is the expected value of the larger one?",
        "E[max(d1, d2)]",
        "161/36",
        dice(2),
        tags=("dice", "expectation", "order-statistics"),
    ),
    GoldenPuzzle(
        "expected-sum-two-dice",
        "Expected sum of two dice",
        "Two fair dice are rolled. What is the expected sum?",
        "E[d1 + d2]",
        "7",
        dice(2),
        tags=("dice", "expectation"),
    ),
    GoldenPuzzle(
        "variance-heads",
        "Variance of the number of heads",
        "Ten fair coins are flipped. What is the variance of the number of heads?",
        "Var[count(c1..c10 == H)]",
        "5/2",
        coins(10),
        tags=("coins", "variance"),
    ),
    GoldenPuzzle(
        "distinct-faces",
        "Expected number of distinct faces",
        "A fair die is rolled six times. How many different faces do you expect to see?",
        "E[" + " + ".join(f"I(count(d1..d6 == {f}) >= 1)" for f in range(1, 7)) + "]",
        "31031/7776",
        dice(6),
        tags=("dice", "expectation", "indicators"),
        notes="Linearity of expectation: 6 · (1 − (5/6)^6).",
    ),
    GoldenPuzzle(
        "loaded-die",
        "A loaded die",
        "A die is loaded so that six is three times as likely as each other face. What "
        "is the probability of rolling a six?",
        "P(d1 == 6)",
        "3/8",
        [{"name": "d1", "domain": D6, "weights": [1, 1, 1, 1, 1, 3]}],
        tags=("dice", "weighted"),
    ),
    GoldenPuzzle(
        "biased-coins-both-heads",
        "Two biased coins, at least one head",
        "Two coins each land heads with probability 3/4. At least one shows heads. What "
        "is the probability that both do?",
        "P(count(c1, c2 == H) == 2 | count(c1, c2 == H) >= 1)",
        "3/5",
        [{"name": f"c{i}", "domain": ["H", "T"], "weights": ["3/4", "1/4"]} for i in (1, 2)],
        tags=("coins", "weighted", "conditional"),
    ),
    GoldenPuzzle(
        "three-heads-in-a-row",
        "Three heads in a row",
        "A fair coin is flipped ten times. What is the probability of seeing at least "
        "three heads in a row?",
        "P(run(3, c1..c10 == H))",
        "65/128",
        coins(10),
        tags=("coins", "runs"),
    ),
    GoldenPuzzle(
        "birthday-months",
        "Birthday problem (months)",
        "Four people are each born in a uniformly random month. What is the probability "
        "that no two share a birth month?",
        "P(all_distinct(m1..m4))",
        "55/96",
        [{"name": f"m{i}", "domain": [str(k) for k in range(1, 13)]} for i in range(1, 5)],
        tags=("birthday", "classic"),
    ),
    GoldenPuzzle(
        "banach-matchbox",
        "Banach's matchbox problem (n = 3)",
        "A smoker carries two matchboxes of 3 matches and takes a match from a random box "
        "each time. When they first find a box empty, what is the probability that the "
        "other box holds exactly 2 matches?",
        "P((count(p1..p4 == L) == 3 and p5 == L) or (count(p1..p4 == R) == 3 and p5 == R))",
        "1/4",
        [{"name": f"p{i}", "domain": ["L", "R"]} for i in range(1, 6)],
        tags=("coins", "classic", "stopping"),
        source="Stefan Banach; Feller, An Introduction to Probability Theory, Vol. I",
        notes="The box is found empty on pick 2n − k + 1 = 5 when the other holds k = 2.",
    ),
    GoldenPuzzle(
        "two-aces",
        "Two aces in five cards",
        "Five cards are dealt from a shuffled 52-card deck. What is the probability of "
        "exactly two aces?",
        "P(count(c1..c5 == ace) == 2)",
        "2162/54145",
        draws=[{"name": "c", "population": {"ace": 4, "other": 48}, "n": 5, "ordered": False}],
        tags=("cards", "without-replacement"),
    ),
    GoldenPuzzle(
        "urn-both-red",
        "Urn: both red given at least one red",
        "An urn holds 3 red and 2 blue balls. Two are drawn without replacement, and at "
        "least one is red. What is the probability that both are?",
        "P(count(b1, b2 == red) == 2 | count(b1, b2 == red) >= 1)",
        "1/3",
        draws=[{"name": "b", "population": {"red": 3, "blue": 2}, "n": 2, "ordered": False}],
        tags=("urn", "without-replacement", "conditional"),
    ),
    GoldenPuzzle(
        "poker-one-pair",
        "Poker: one pair",
        "What is the probability that a five-card poker hand is exactly one pair?",
        "P(multiplicities(c1..c5) == [2, 1, 1, 1])",
        "352/833",
        draws=[_DECK_RANKS],
        tags=("cards", "poker", "without-replacement"),
    ),
    GoldenPuzzle(
        "poker-two-pair",
        "Poker: two pair",
        "What is the probability that a five-card poker hand is two pair?",
        "P(multiplicities(c1..c5) == [2, 2, 1])",
        "198/4165",
        draws=[_DECK_RANKS],
        tags=("cards", "poker", "without-replacement"),
    ),
    GoldenPuzzle(
        "poker-three-of-a-kind",
        "Poker: three of a kind",
        "What is the probability that a five-card poker hand is three of a kind?",
        "P(multiplicities(c1..c5) == [3, 1, 1])",
        "88/4165",
        draws=[_DECK_RANKS],
        tags=("cards", "poker", "without-replacement"),
    ),
    GoldenPuzzle(
        "poker-full-house",
        "Poker: full house",
        "What is the probability that a five-card poker hand is a full house?",
        "P(multiplicities(c1..c5) == [3, 2])",
        "6/4165",
        draws=[_DECK_RANKS],
        tags=("cards", "poker", "without-replacement"),
    ),
    GoldenPuzzle(
        "poker-four-of-a-kind",
        "Poker: four of a kind",
        "What is the probability that a five-card poker hand is four of a kind?",
        "P(multiplicities(c1..c5) == [4, 1])",
        "1/4165",
        draws=[_DECK_RANKS],
        tags=("cards", "poker", "without-replacement"),
    ),
    GoldenPuzzle(
        "poker-flush",
        "Poker: five cards of one suit",
        "What is the probability that all five cards of a poker hand share a suit "
        "(straight flushes included)?",
        "P(multiplicities(c1..c5) == [5])",
        "33/16660",
        draws=[_DECK_SUITS],
        tags=("cards", "poker", "without-replacement"),
        notes="Counts straight and royal flushes too: 5,148 of 2,598,960 hands.",
    ),
]

_BY_ID = {g.id: g for g in GOLDEN}


@cache
def _compile(puzzle_id: str) -> PuzzleSpec:
    g = _BY_ID[puzzle_id]
    base = PuzzleSpec.model_validate(
        {"variables": g.variables, "draws": g.draws, "query": {"type": "and", "args": []}}
    )
    return apply_query(base, g.query)


def get(puzzle_id: str) -> GoldenPuzzle:
    return _BY_ID[puzzle_id]
