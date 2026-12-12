"""Random puzzle families. Each family draws one candidate spec from an RNG.

``level`` (0 = easy, 1 = medium, 2 = hard) nudges the size and shape of the candidate;
the final tier is decided by :func:`ppe.generate.quality.difficulty` on the solved
puzzle, and :func:`ppe.generate.generate` keeps drawing until the tier matches.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from typing import Any

from ppe.dsl.schema import PuzzleSpec

Spec = dict[str, Any]
Family = Callable[[random.Random, int], PuzzleSpec]

OPS_COND = [">=", "<=", ">", "<"]


def _coins(n: int, weights: list[Any] | None = None) -> list[Spec]:
    out: list[Spec] = []
    for i in range(1, n + 1):
        v: Spec = {"name": f"c{i}", "domain": ["H", "T"]}
        if weights:
            v["weights"] = weights
        out.append(v)
    return out


def _dice(n: int, sides: int) -> list[Spec]:
    dom = [str(i) for i in range(1, sides + 1)]
    return [{"name": f"d{i}", "domain": dom} for i in range(1, n + 1)]


def _names(vs: list[Spec]) -> list[str]:
    return [v["name"] for v in vs]


def _spec(
    variables: list[Spec], constraints: list[Spec], query: Spec, draws: list[Spec] | None = None
) -> PuzzleSpec:
    return PuzzleSpec.model_validate(
        {"variables": variables, "draws": draws or [], "constraints": constraints, "query": query}
    )


def coins(rng: random.Random, level: int) -> PuzzleSpec:
    n = rng.randint(*[(2, 3), (3, 5), (5, 8)][level])
    weights = None
    if level >= 1 and rng.random() < 0.35:
        weights = rng.choice([["2/3", "1/3"], ["3/4", "1/4"], ["3/5", "2/5"]])
    vs = _coins(n, weights)
    names = _names(vs)
    op = rng.choice([">=", "<="])
    k = rng.randint(1, n - 1)
    cond: list[Spec] = [{"type": "count_eq", "values": ["H"], "vars": names, "op": op, "k": k}]
    if level == 2 and rng.random() < 0.5:
        cond.append({"type": "value_eq", "var": names[0], "value": rng.choice(["H", "T"])})
    kind = rng.random()
    if kind < 0.6:
        query: Spec = {
            "type": "count_eq",
            "values": ["H"],
            "vars": names,
            "op": "==",
            "k": rng.randint(0, n),
        }
    elif kind < 0.85:
        query = {"type": "value_eq", "var": rng.choice(names), "value": "H"}
    else:
        half = names[: n // 2] or names[:1]
        query = {"type": "count_eq", "values": ["H"], "vars": half, "op": ">=", "k": 1}
    return _spec(vs, cond, query)


def dice(rng: random.Random, level: int) -> PuzzleSpec:
    n = rng.randint(*[(2, 2), (2, 3), (3, 4)][level])
    sides = rng.choice([[6], [4, 6], [6, 8]][level])
    vs = _dice(n, sides)
    names = _names(vs)
    lo, hi = n, n * sides
    c = rng.random()
    if c < 0.4:
        cond: Spec = {
            "type": "sum_eq",
            "vars": names,
            "op": rng.choice(OPS_COND),
            "k": rng.randint(lo + 1, hi - 1),
        }
    elif c < 0.6:
        cond = {
            "type": "count_eq",
            "values": [str(rng.randint(1, sides))],
            "vars": names,
            "op": ">=",
            "k": 1,
        }
    elif c < 0.8:
        cond = {
            "type": "var_cmp",
            "left": names[0],
            "op": rng.choice(["!=", ">", "<"]),
            "right": names[1],
        }
    else:
        cond = {"type": "max_cmp", "vars": names, "op": ">=", "k": rng.randint(2, sides)}
    q = rng.random()
    if q < 0.45:
        query: Spec = {"type": "sum_eq", "vars": names, "op": "==", "k": rng.randint(lo, hi)}
    elif q < 0.65:
        query = {
            "type": "count_eq",
            "values": [str(rng.randint(1, sides))],
            "vars": names,
            "op": rng.choice(["==", ">="]),
            "k": rng.randint(1, n),
        }
    elif q < 0.8:
        query = {"type": "var_cmp", "left": names[-1], "op": ">", "right": names[0]}
    elif q < 0.9:
        query = {"type": "all_distinct", "vars": names}
    else:
        query = {"type": "min_cmp", "vars": names, "op": "<=", "k": rng.randint(1, sides - 1)}
    return _spec(vs, [cond], query)


def cards(rng: random.Random, level: int) -> PuzzleSpec:
    n = rng.randint(*[(2, 3), (3, 5), (5, 5)][level])
    pick = rng.random()
    if level == 2 and pick < 0.5:
        ranks = ["A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"]
        draw = {"name": "h", "population": dict.fromkeys(ranks, 4), "n": 5, "ordered": False}
        names = [f"h{i}" for i in range(1, 6)]
        pattern = rng.choice([[2, 1, 1, 1], [2, 2, 1], [3, 1, 1], [3, 2], [4, 1]])
        cond: list[Spec] = []
        if rng.random() < 0.5:
            cond = [{"type": "count_eq", "values": ["A"], "vars": names, "op": ">=", "k": 1}]
        query: Spec = {"type": "multiplicities", "vars": names, "pattern": pattern}
        return _spec([], cond, query, [draw])
    if pick < 0.5:
        pop = {"ace": 4, "other": 48}
        target = "ace"
    else:
        pop = {"heart": 13, "other": 39}
        target = "heart"
    draw = {"name": "c", "population": pop, "n": n, "ordered": False}
    names = [f"c{i}" for i in range(1, n + 1)]
    cond = []
    if level >= 1:
        cond = [{"type": "count_eq", "values": [target], "vars": names, "op": ">=", "k": 1}]
    query = {
        "type": "count_eq",
        "values": [target],
        "vars": names,
        "op": rng.choice(["==", ">="]),
        "k": rng.randint(1, min(n, 3)),
    }
    return _spec([], cond, query, [draw])


def urns(rng: random.Random, level: int) -> PuzzleSpec:
    colours = ["red", "blue", "green"][: 2 + (level == 2)]
    pop = {c: rng.randint(1, 3 + level) for c in colours}
    total = sum(pop.values())
    n = rng.randint(2, min(total, 2 + level))
    ordered = level >= 1 and rng.random() < 0.5
    draw = {"name": "b", "population": pop, "n": n, "ordered": ordered}
    names = [f"b{i}" for i in range(1, n + 1)]
    colour = rng.choice(colours)
    cond: list[Spec] = []
    if rng.random() < 0.7:
        cond = [{"type": "count_eq", "values": [colour], "vars": names, "op": ">=", "k": 1}]
    if ordered and rng.random() < 0.6:
        query: Spec = {"type": "value_eq", "var": names[0], "value": colour}
    elif level == 2 and rng.random() < 0.4:
        query = {"type": "all_distinct", "vars": names}
    else:
        query = {"type": "count_eq", "values": [colour], "vars": names, "op": "==", "k": n}
    return _spec([], cond, query, [draw])


def bayes(rng: random.Random, level: int) -> PuzzleSpec:
    if rng.random() < 0.5:
        # Coins of different biases; observe some flips.
        hyps = rng.choice([["fair", "biased"], ["fair", "biased", "double"]][: 1 + (level > 0)])
        bias = {
            "fair": ["1/2", "1/2"],
            "biased": rng.choice([["3/4", "1/4"], ["2/3", "1/3"]]),
            "double": [1, 0],
        }
        prior: Spec = {"name": "coin", "domain": hyps}
        if level >= 1 and rng.random() < 0.5:
            prior["weights"] = [rng.randint(1, 3) for _ in hyps]
        flips = rng.randint(1, 1 + level)
        vs: list[Spec] = [prior]
        for i in range(1, flips + 1):
            vs.append(
                {
                    "name": f"f{i}",
                    "domain": ["H", "T"],
                    "parents": ["coin"],
                    "cpt": {h: bias[h] for h in hyps},
                }
            )
        obs = [
            {"type": "value_eq", "var": f"f{i}", "value": rng.choice(["H", "H", "T"])}
            for i in range(1, flips + 1)
        ]
        query: Spec = {"type": "value_eq", "var": "coin", "value": rng.choice(hyps[1:])}
        return _spec(vs, obs, query)
    # Diagnostic test with a base rate.
    prev = rng.choice(["1/100", "1/50", "1/20", "1/10"][: 2 + level])
    sens = rng.choice(["9/10", "19/20", "99/100"])
    fpr = rng.choice(["1/10", "1/20", "1/100"])
    from fractions import Fraction

    vs = [
        {"name": "sick", "domain": ["yes", "no"], "weights": [prev, str(1 - Fraction(prev))]},
    ]
    tests = 1 + (level == 2 and rng.random() < 0.5)
    for i in range(1, tests + 1):
        vs.append(
            {
                "name": f"t{i}",
                "domain": ["pos", "neg"],
                "parents": ["sick"],
                "cpt": {
                    "yes": [sens, str(1 - Fraction(sens))],
                    "no": [fpr, str(1 - Fraction(fpr))],
                },
            }
        )
    obs = [{"type": "value_eq", "var": f"t{i}", "value": "pos"} for i in range(1, tests + 1)]
    return _spec(vs, obs, {"type": "value_eq", "var": "sick", "value": "yes"})


def streaks(rng: random.Random, level: int) -> PuzzleSpec:
    n = rng.randint(*[(4, 6), (6, 9), (9, 12)][level])
    length = rng.randint(2 + (level > 0), 3 + (level > 1))
    vs = _coins(n)
    names = _names(vs)
    cond: list[Spec] = []
    if level >= 1 and rng.random() < 0.5:
        cond = [
            {
                "type": "count_eq",
                "values": ["H"],
                "vars": names,
                "op": rng.choice([">=", "=="]),
                "k": rng.randint(length, n - 1),
            }
        ]
    value = rng.choice(["H", "T"])
    query: Spec = {"type": "run", "vars": names, "length": length, "values": [value]}
    return _spec(vs, cond, query)


def expected_value(rng: random.Random, level: int) -> PuzzleSpec:
    n = rng.randint(2, 2 + level)
    sides = rng.choice([4, 6, 8][: 2 + (level > 0)])
    vs = _dice(n, sides)
    names = _names(vs)
    args = [{"type": "var", "name": x} for x in names]
    pick = rng.random()
    if pick < 0.35:
        expr: Spec = {"type": "max", "args": args}
    elif pick < 0.55:
        expr = {"type": "min", "args": args}
    elif pick < 0.75:
        expr = {"type": "sum", "vars": names}
    else:
        expr = {"type": "abs", "arg": {"type": "sub", "left": args[0], "right": args[1]}}
    cond: list[Spec] = []
    if level >= 1 and rng.random() < 0.6:
        cond = [{"type": "var_cmp", "left": names[0], "op": "!=", "right": names[1]}]
    kind = "variance" if level == 2 and rng.random() < 0.4 else "expectation"
    return _spec(vs, cond, {"type": kind, "expr": expr})


FAMILY_FUNCS: dict[str, Family] = {
    "coins": coins,
    "dice": dice,
    "cards": cards,
    "urns": urns,
    "bayes": bayes,
    "streaks": streaks,
    "expected_value": expected_value,
}
