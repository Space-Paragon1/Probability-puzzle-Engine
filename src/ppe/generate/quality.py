"""Puzzle quality: the non-triviality filter, difficulty score and canonical form.

* :func:`triviality` says why a puzzle is not worth asking (answer 0 or 1, a condition
  that is always true, a constraint that removes nothing, an impossible condition), or
  returns ``None``.
* :func:`difficulty` scores a puzzle from 0 to 10 from its features: size of the state
  space, number and kind of constraints, size of the answer's denominator, dependence
  between variables, and the **trap score**, how far the answer is from the naive one
  you get by ignoring the condition. Tier boundaries are the terciles of the golden
  suite (see ``tests/test_generation.py``).
* :func:`canonical_key` normalises variable names and orderings so that two puzzles
  that differ only by renaming or reordering get the same key.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass
from fractions import Fraction
from typing import Any, Literal

from ppe.core.result import ExactSolveResult
from ppe.dsl.schema import (
    AllDistinct,
    AndEvent,
    Compare,
    EventNode,
    Increasing,
    Multiplicities,
    NotEvent,
    OrEvent,
    PuzzleSpec,
    Run,
    iter_events,
)

Tier = Literal["easy", "medium", "hard"]

#: Score boundaries between tiers, from the terciles of the golden suite.
EASY_MAX = 2.45
MEDIUM_MAX = 3.55


def _without_constraint(spec: PuzzleSpec, i: int | None) -> PuzzleSpec:
    data = spec.model_dump(mode="json", exclude_none=True)
    data["constraints"] = (
        [] if i is None else data["constraints"][:i] + data["constraints"][i + 1 :]
    )
    return PuzzleSpec.model_validate(data)


def triviality(spec: PuzzleSpec, result: ExactSolveResult) -> str | None:
    """Why the puzzle is trivial, or ``None`` if it is fine."""
    from ppe.core.exact import solve_exact

    if result.status != "ok":
        return "the condition is impossible"
    if result.kind == "probability" and result.fraction in (0, 1):
        return f"the answer is exactly {result.fraction}"
    if result.kind == "variance" and result.fraction == 0:
        return "the variance is zero"
    if spec.constraints:
        if result.mass_given == 1:
            return "the condition is always true"
        if len(spec.constraints) > 1:
            for i in range(len(spec.constraints)):
                other = solve_exact(_without_constraint(spec, i))
                if other.mass_given == result.mass_given:
                    return f"constraint {i} removes no state the others keep"
    return None


@dataclass(frozen=True)
class Difficulty:
    score: float
    tier: Tier
    trap: float
    naive: str | None
    features: dict[str, float]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _complexity(e: EventNode) -> float:
    w = 0.0
    for node in iter_events(e):
        if isinstance(node, (AndEvent, OrEvent, NotEvent)):
            w += 0.5
        elif isinstance(node, (Run, Multiplicities, AllDistinct, Increasing)):
            w += 1.5
        elif isinstance(node, Compare):
            w += 1.2
        else:
            w += 1.0
    return w


def tier_for(score: float) -> Tier:
    if score <= EASY_MAX:
        return "easy"
    if score <= MEDIUM_MAX:
        return "medium"
    return "hard"


def difficulty(
    spec: PuzzleSpec, result: ExactSolveResult, naive: ExactSolveResult | None = None
) -> Difficulty:
    """Score a solved puzzle (0 = trivial, 10 = very hard)."""
    size = max(1, spec.state_space_size())
    answer = result.fraction if result.fraction is not None else Fraction(0)
    denom = answer.denominator
    trap = 0.0
    naive_s: str | None = None
    if naive is not None and naive.fraction is not None and result.fraction is not None:
        trap = float(abs(naive.fraction - result.fraction))
        naive_s = str(naive.fraction)
    dependent = any(v.parents for v in spec.variables) or bool(spec.draws)
    cond = sum(_complexity(c) for c in spec.constraints)
    query = _complexity(spec.query) if result.kind == "probability" else 1.5  # type: ignore[arg-type]
    features = {
        "log10_states": math.log10(size),
        "condition_complexity": cond,
        "query_complexity": query,
        "log10_denominator": math.log10(denom),
        "trap": trap,
        "dependent": 1.0 if dependent else 0.0,
        "value_query": 1.0 if result.kind != "probability" else 0.0,
    }
    score = (
        0.45 * min(features["log10_states"], 8)
        + 0.35 * min(cond, 6)
        + 0.25 * min(query, 6)
        + 0.6 * min(features["log10_denominator"], 6)
        + 4.0 * trap
        + 0.8 * features["dependent"]
        + 0.6 * features["value_query"]
    )
    score = round(min(10.0, score), 2)
    return Difficulty(
        score=score, tier=tier_for(score), trap=round(trap, 4), naive=naive_s, features=features
    )


# ── Canonical form ──────────────────────────────────────────────────────────


def _rename(obj: Any, mapping: dict[str, str]) -> Any:
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            if k in ("var", "left", "right", "name") and isinstance(v, str) and v in mapping:
                out[k] = mapping[v]
            elif k in ("vars", "parents") and isinstance(v, list):
                out[k] = (
                    sorted(str(mapping.get(x, x)) for x in v)
                    if k == "vars" and _symmetric_ctx(obj)
                    else [mapping.get(x, x) for x in v]
                )
            else:
                out[k] = _rename(v, mapping)
        return out
    if isinstance(obj, list):
        return [_rename(x, mapping) for x in obj]
    return obj


def _symmetric_ctx(node: dict[str, Any]) -> bool:
    return node.get("type") in (
        "count_eq",
        "sum_eq",
        "max_cmp",
        "min_cmp",
        "all_distinct",
        "multiplicities",
        "sum",
        "count",
    )


def canonical_form(spec: PuzzleSpec) -> dict[str, Any]:
    """Spec with variables renamed ``v1, v2, ...`` in declaration order and symmetric
    lists and constraint order normalised."""
    data = spec.model_dump(mode="json", exclude_none=True)
    names = [n for n, _ in spec.all_variables()]
    mapping = {n: f"v{i + 1}" for i, n in enumerate(names)}
    variables = []
    for v in data["variables"]:
        v = dict(v)
        v["name"] = mapping[v["name"]]
        if "parents" in v:
            v["parents"] = [mapping[p] for p in v["parents"]]
        variables.append(v)
    draws = []
    for j, d in enumerate(data.get("draws", [])):
        d = dict(d)
        for i, n in enumerate(spec.draws[j].var_names):
            mapping[n] = f"w{j + 1}_{i + 1}"
        d["name"] = f"w{j + 1}_"
        draws.append(d)
    constraints = sorted(
        (_rename(c, mapping) for c in data["constraints"]),
        key=lambda c: json.dumps(c, sort_keys=True),
    )
    return {
        "variables": variables,
        "draws": draws,
        "constraints": constraints,
        "query": _rename(data["query"], mapping),
    }


def canonical_key(spec: PuzzleSpec) -> str:
    """A short hash of the canonical form; equal for renamed or reordered copies."""
    blob = json.dumps(canonical_form(spec), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()[:16]
