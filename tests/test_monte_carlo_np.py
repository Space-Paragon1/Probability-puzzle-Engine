"""The vectorised NumPy Monte Carlo engine agrees with the exact solver."""

from __future__ import annotations

import pytest

np = pytest.importorskip("numpy")

from ppe.core.exact import solve_exact  # noqa: E402
from ppe.core.monte_carlo import solve_monte_carlo  # noqa: E402
from ppe.core.monte_carlo_np import NotVectorizable  # noqa: E402
from ppe.dsl.schema import PuzzleSpec  # noqa: E402
from ppe.library import GOLDEN, get  # noqa: E402
from tests.helpers import coins, dice  # noqa: E402
from tests.helpers import spec as _spec  # noqa: E402

MC_GOLDEN = [g for g in GOLDEN if g.spec().query_kind in ("probability", "expectation")]


def spec(variables, constraints, query):
    return _spec(variables, query, *constraints)


def _exact(puzzle: PuzzleSpec) -> float:
    r = solve_exact(puzzle)
    return float(r.value if r.value is not None else r.probability)  # type: ignore[arg-type]


@pytest.mark.parametrize("g", MC_GOLDEN, ids=lambda g: g.id)
def test_numpy_engine_matches_exact(g):
    puzzle = g.spec()
    r = solve_monte_carlo(puzzle, 60_000, seed=11, engine="numpy", confidence=0.9999)
    assert r.engine == "numpy"
    lo, hi = r.confidence_interval
    assert lo - 1e-9 <= _exact(puzzle) <= hi + 1e-9


def test_auto_engine_uses_numpy_only_for_large_runs():
    puzzle = get("dice-sum-7").spec()
    assert solve_monte_carlo(puzzle, 5_000, seed=1).engine == "python"
    assert solve_monte_carlo(puzzle, 50_000, seed=1).engine == "numpy"
    assert solve_monte_carlo(puzzle, 50_000, seed=1, engine="python").engine == "python"


def test_numpy_engine_is_reproducible():
    puzzle = get("poker-flush").spec()
    a = solve_monte_carlo(puzzle, 30_000, seed=5, engine="numpy")
    b = solve_monte_carlo(puzzle, 30_000, seed=5, engine="numpy")
    assert a == b


def test_numpy_target_halfwidth_stops_early():
    puzzle = get("dice-sum-7").spec()
    r = solve_monte_carlo(puzzle, 2_000_000, seed=2, engine="numpy", target_halfwidth=0.01)
    assert r.stopped_early
    assert r.counts["trials"] < 2_000_000
    lo, hi = r.confidence_interval
    assert (hi - lo) / 2 <= 0.01


def test_numpy_max_seconds():
    puzzle = get("dice-sum-7").spec()
    r = solve_monte_carlo(puzzle, 5_000_000, seed=2, engine="numpy", max_seconds=0.0)
    assert r.stopped_early
    assert r.counts["trials"] < 5_000_000


def test_numpy_no_accepted_samples():
    puzzle = spec(
        dice(2),
        [{"type": "sum_eq", "vars": ["d1", "d2"], "op": ">", "k": 12}],
        {"type": "value_eq", "var": "d1", "value": "6"},
    )
    r = solve_monte_carlo(puzzle, 30_000, seed=1, engine="numpy")
    assert r.status == "no_accepted_samples"
    assert r.probability is None


def test_numpy_expression_queries():
    puzzle = spec(
        dice(3),
        [],
        {
            "type": "expectation",
            "expr": {
                "type": "abs",
                "arg": {
                    "type": "sub",
                    "left": {
                        "type": "max",
                        "args": [{"type": "var", "name": f"d{i}"} for i in (1, 2, 3)],
                    },
                    "right": {
                        "type": "mul",
                        "args": [{"type": "const", "value": 2}, {"type": "var", "name": "d1"}],
                    },
                },
            },
        },
    )
    r = solve_monte_carlo(puzzle, 100_000, seed=4, engine="numpy", confidence=0.9999)
    lo, hi = r.confidence_interval
    assert lo <= _exact(puzzle) <= hi


def test_numpy_boolean_composites_and_count():
    puzzle = spec(
        coins(4),
        [
            {
                "type": "or",
                "args": [
                    {
                        "type": "count_eq",
                        "vars": ["c1", "c2", "c3", "c4"],
                        "values": ["H"],
                        "op": ">=",
                        "k": 2,
                    },
                    {"type": "not", "arg": {"type": "in_set", "var": "c1", "values": ["H"]}},
                ],
            }
        ],
        {
            "type": "and",
            "args": [
                {"type": "run", "vars": ["c1", "c2", "c3", "c4"], "length": 2, "values": ["H"]},
                {
                    "type": "compare",
                    "left": {"type": "count", "vars": ["c1", "c2"], "values": ["H"]},
                    "op": "<=",
                    "right": {
                        "type": "indicator",
                        "event": {"type": "value_eq", "var": "c3", "value": "T"},
                    },
                },
            ],
        },
    )
    r = solve_monte_carlo(puzzle, 100_000, seed=9, engine="numpy", confidence=0.9999)
    lo, hi = r.confidence_interval
    assert lo <= _exact(puzzle) <= hi


def test_numpy_symbolic_compare_and_all_distinct():
    puzzle = spec(
        dice(3),
        [{"type": "all_distinct", "vars": ["d1", "d2", "d3"]}],
        {
            "type": "and",
            "args": [
                {"type": "var_cmp", "left": "d1", "op": "<", "right": "d2"},
                {"type": "increasing", "vars": ["d2", "d3"], "strict": False},
                {"type": "min_cmp", "vars": ["d1", "d2", "d3"], "op": "<=", "k": 2},
            ],
        },
    )
    r = solve_monte_carlo(puzzle, 80_000, seed=3, engine="numpy", confidence=0.9999)
    lo, hi = r.confidence_interval
    assert lo <= _exact(puzzle) <= hi


def test_numpy_text_comparison_is_vectorised():
    puzzle = spec(
        coins(2),
        [],
        {
            "type": "compare",
            "left": {"type": "var", "name": "c1"},
            "op": "==",
            "right": {"type": "var", "name": "c2"},
        },
    )
    r = solve_monte_carlo(puzzle, 40_000, seed=3, engine="numpy", confidence=0.9999)
    lo, hi = r.confidence_interval
    assert lo <= 0.5 <= hi


def test_numpy_mixed_comparison_falls_back():
    puzzle = spec(
        [*coins(1), *dice(1)],
        [],
        {
            "type": "compare",
            "left": {"type": "var", "name": "c1"},
            "op": "!=",
            "right": {"type": "var", "name": "d1"},
        },
    )
    with pytest.raises(NotVectorizable):
        solve_monte_carlo(puzzle, 30_000, seed=1, engine="numpy")
    r = solve_monte_carlo(puzzle, 30_000, seed=1)
    assert r.engine == "python"
    assert r.probability == 1.0


def test_numpy_impossible_multiplicity_pattern():
    puzzle = spec(
        coins(3), [], {"type": "multiplicities", "vars": ["c1", "c2", "c3"], "pattern": [1, 1, 1]}
    )
    r = solve_monte_carlo(puzzle, 30_000, seed=1, engine="numpy")
    assert r.probability == 0.0
