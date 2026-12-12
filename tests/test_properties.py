"""Phase 2.5 and 4.2: property-based tests with Hypothesis.

Random small puzzles are generated and checked against laws every correct solver must
obey, and every exact method is checked against brute-force enumeration.
"""

from __future__ import annotations

import random
from fractions import Fraction
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from ppe.core.exact import solve_exact
from ppe.core.result import SolverError
from ppe.dsl.schema import PuzzleSpec

OPS = ["==", "!=", ">=", "<=", ">", "<"]
SETTINGS = settings(max_examples=120, deadline=None, suppress_health_check=[HealthCheck.too_slow])


@st.composite
def variables(draw: st.DrawFn) -> list[dict[str, Any]]:
    n = draw(st.integers(1, 4))
    out = []
    for i in range(1, n + 1):
        k = draw(st.integers(2, 4))
        v: dict[str, Any] = {"name": f"x{i}", "domain": [str(j) for j in range(1, k + 1)]}
        if draw(st.booleans()):
            v["weights"] = [draw(st.integers(0, 4)) for _ in range(k)]
            if sum(v["weights"]) == 0:
                v["weights"][0] = 1
        out.append(v)
    return out


@st.composite
def event(draw: st.DrawFn, vs: list[dict[str, Any]], depth: int = 0) -> dict[str, Any]:
    names = [v["name"] for v in vs]
    kinds = ["sum", "count", "value", "cmp", "max", "distinct", "in"]
    if depth < 2:
        kinds += ["and", "or", "not"]
    kind = draw(st.sampled_from(kinds))
    subset = draw(st.lists(st.sampled_from(names), min_size=1, max_size=len(names), unique=True))
    op = draw(st.sampled_from(OPS))
    if kind == "sum":
        return {"type": "sum_eq", "vars": subset, "op": op, "k": draw(st.integers(0, 12))}
    if kind == "count":
        return {
            "type": "count_eq",
            "vars": subset,
            "values": ["1"],
            "op": op,
            "k": draw(st.integers(0, 3)),
        }
    if kind == "value":
        v = draw(st.sampled_from(vs))
        return {"type": "value_eq", "var": v["name"], "value": draw(st.sampled_from(v["domain"]))}
    if kind == "in":
        v = draw(st.sampled_from(vs))
        vals = draw(st.lists(st.sampled_from(v["domain"]), min_size=1, unique=True))
        return {"type": "in_set", "var": v["name"], "values": vals}
    if kind == "cmp":
        return {
            "type": "var_cmp",
            "left": draw(st.sampled_from(names)),
            "op": op,
            "right": draw(st.sampled_from(names)),
        }
    if kind == "max":
        return {"type": "max_cmp", "vars": subset, "op": op, "k": draw(st.integers(1, 4))}
    if kind == "distinct":
        if len(subset) < 2:
            return {"type": "and", "args": []}
        return {"type": "all_distinct", "vars": subset}
    if kind == "not":
        return {"type": "not", "arg": draw(event(vs, depth + 1))}
    args = draw(st.lists(event(vs, depth + 1), min_size=1, max_size=3))
    return {"type": kind, "args": args}


@st.composite
def puzzles(draw: st.DrawFn) -> PuzzleSpec:
    vs = draw(variables())
    cons = draw(st.lists(event(vs), max_size=2))
    return PuzzleSpec.model_validate(
        {"variables": vs, "constraints": cons, "query": draw(event(vs))}
    )


def _with(spec: PuzzleSpec, **changes: Any) -> PuzzleSpec:
    data = spec.model_dump(mode="json", exclude_none=True)
    data.update(changes)
    return PuzzleSpec.model_validate(data)


@SETTINGS
@given(puzzles())
def test_probability_is_in_unit_interval(spec: PuzzleSpec) -> None:
    r = solve_exact(spec)
    if r.fraction is not None:
        assert 0 <= r.fraction <= 1


@SETTINGS
@given(puzzles())
def test_complement_rule(spec: PuzzleSpec) -> None:
    r = solve_exact(spec)
    q = spec.model_dump(mode="json", exclude_none=True)["query"]
    neg = solve_exact(_with(spec, query={"type": "not", "arg": q}))
    if r.fraction is None:
        assert neg.fraction is None
    else:
        assert r.fraction + neg.fraction == 1  # type: ignore[operator]


@SETTINGS
@given(puzzles(), st.randoms(use_true_random=False))
def test_permuting_variables_does_not_change_the_answer(
    spec: PuzzleSpec, rnd: random.Random
) -> None:
    data = spec.model_dump(mode="json", exclude_none=True)
    rnd.shuffle(data["variables"])
    assert solve_exact(PuzzleSpec.model_validate(data)).fraction == solve_exact(spec).fraction


@SETTINGS
@given(puzzles())
def test_adding_an_always_true_constraint_changes_nothing(spec: PuzzleSpec) -> None:
    data = spec.model_dump(mode="json", exclude_none=True)
    name = data["variables"][0]["name"]
    tautology = {"type": "in_set", "var": name, "values": data["variables"][0]["domain"]}
    other = _with(spec, constraints=[*data["constraints"], tautology])
    assert solve_exact(other).fraction == solve_exact(spec).fraction


@SETTINGS
@given(puzzles())
def test_uniform_weights_match_no_weights(spec: PuzzleSpec) -> None:
    data = spec.model_dump(mode="json", exclude_none=True)
    for v in data["variables"]:
        v.pop("weights", None)
    plain = PuzzleSpec.model_validate(data)
    for v in data["variables"]:
        v["weights"] = [7] * len(v["domain"])
    weighted = PuzzleSpec.model_validate(data)
    assert solve_exact(plain).fraction == solve_exact(weighted).fraction


@SETTINGS
@given(puzzles())
def test_product_rule(spec: PuzzleSpec) -> None:
    """P(Q | G) · P(G) = P(Q ∧ G)."""
    r = solve_exact(spec)
    data = spec.model_dump(mode="json", exclude_none=True)
    joint = _with(
        spec, constraints=[], query={"type": "and", "args": [*data["constraints"], data["query"]]}
    )
    p_qg = solve_exact(joint).fraction
    if r.fraction is None:
        assert r.mass_given == 0
    else:
        assert r.fraction * r.mass_given == p_qg


@SETTINGS
@given(puzzles())
def test_every_exact_method_agrees_with_brute_force(spec: PuzzleSpec) -> None:
    brute = solve_exact(spec, method="enumeration")
    for method in ("symmetry", "dp"):
        try:
            other = solve_exact(spec, method=method)  # type: ignore[arg-type]
        except SolverError:
            continue
        assert other.fraction == brute.fraction, method
        assert other.mass_given == brute.mass_given, method
        assert other.counts == brute.counts, method


@settings(max_examples=40, deadline=None)
@given(st.integers(1, 6), st.sampled_from([2, 4, 6]), st.integers(0, 40), st.sampled_from(OPS))
def test_dp_matches_brute_force_on_dice_sums(n: int, sides: int, k: int, op: str) -> None:
    dom = [str(i) for i in range(1, sides + 1)]
    vs = [{"name": f"d{i}", "domain": dom} for i in range(1, n + 1)]
    names = [v["name"] for v in vs]
    spec = PuzzleSpec.model_validate(
        {"variables": vs, "query": {"type": "sum_eq", "vars": names, "op": op, "k": k}}
    )
    assert (
        solve_exact(spec, method="dp").fraction == solve_exact(spec, method="enumeration").fraction
    )


@settings(max_examples=40, deadline=None)
@given(puzzles())
def test_expectation_of_indicator_is_probability(spec: PuzzleSpec) -> None:
    data = spec.model_dump(mode="json", exclude_none=True)
    e = _with(
        spec, query={"type": "expectation", "expr": {"type": "indicator", "event": data["query"]}}
    )
    assert solve_exact(e).fraction == solve_exact(spec).fraction


def test_distribution_sums_to_one() -> None:
    from tests.helpers import q

    r = solve_exact(q("Dist[d1 + d2 | d1 != d2]", dice=2))
    assert r.distribution is not None
    assert sum(p for _, p in r.distribution) == 1
    assert dict(r.distribution)[7] == Fraction(6, 30)


@pytest.mark.parametrize("n", [1, 2, 3])
def test_variance_of_dice_sum(n: int) -> None:
    from tests.helpers import q

    names = " + ".join(f"d{i}" for i in range(1, n + 1))
    assert solve_exact(q(f"Var[{names}]", dice=n)).fraction == Fraction(35 * n, 12)
