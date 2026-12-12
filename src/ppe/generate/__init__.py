"""Puzzle generation: families, non-triviality filter, difficulty and deduplication.

>>> from ppe.generate import generate
>>> g = generate("dice", difficulty="medium", seed=1)
>>> g.difficulty.tier
'medium'
"""

from __future__ import annotations

import random
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Literal

from ppe.core.result import ExactSolveResult, SolverError, format_fraction
from ppe.dsl.schema import PuzzleSpec
from ppe.dsl.text import to_text
from ppe.generate.families import FAMILY_FUNCS
from ppe.generate.quality import Difficulty as DifficultyScore
from ppe.generate.quality import canonical_key, difficulty, triviality
from ppe.generate.render import render_question

Difficulty = Literal["easy", "medium", "hard"]
FAMILIES = frozenset(FAMILY_FUNCS)
LEVEL = {"easy": 0, "medium": 1, "hard": 2}
MAX_ATTEMPTS = 400

__all__ = [
    "FAMILIES",
    "Difficulty",
    "GeneratedPuzzle",
    "generate",
    "generate_batch",
]


@dataclass(frozen=True)
class GeneratedPuzzle:
    family: str
    spec: PuzzleSpec
    result: ExactSolveResult
    difficulty: DifficultyScore
    question: str
    text: str
    key: str
    seed: int | None

    @property
    def answer(self) -> str | None:
        return format_fraction(self.result.fraction)

    def to_dict(self) -> dict[str, Any]:
        return {
            "family": self.family,
            "seed": self.seed,
            "question": self.question,
            "text": self.text,
            "answer": self.answer,
            "answer_float": float(self.result.fraction)
            if self.result.fraction is not None
            else None,
            "kind": self.result.kind,
            "difficulty": self.difficulty.to_dict(),
            "key": self.key,
            "spec": self.spec.model_dump(mode="json", exclude_none=True),
        }


def _evaluate(spec: PuzzleSpec) -> tuple[ExactSolveResult, DifficultyScore] | None:
    from ppe.solve import naive_result, solve_exact

    try:
        result = solve_exact(spec, max_states=2_000_000)
    except SolverError:
        return None
    if triviality(spec, result) is not None:
        return None
    return result, difficulty(spec, result, naive_result(spec))


def generate(
    family: str = "any",
    *,
    difficulty: Difficulty | None = None,
    seed: int | None = None,
    exclude: set[str] | None = None,
) -> GeneratedPuzzle:
    """One non-trivial puzzle of ``family`` (or any family), at ``difficulty`` if given.

    Raises :class:`ValueError` if no suitable puzzle turns up within the attempt budget.
    """
    if family != "any" and family not in FAMILY_FUNCS:
        raise ValueError(f"unknown family {family!r}; choose from {sorted(FAMILIES)}")
    rng = random.Random(seed)
    names = sorted(FAMILIES) if family == "any" else [family]
    best: tuple[float, GeneratedPuzzle] | None = None
    for attempt in range(MAX_ATTEMPTS):
        fam = rng.choice(names)
        level = LEVEL[difficulty] if difficulty else rng.randint(0, 2)
        # Drift the requested level after many misses so every tier stays reachable.
        if difficulty and attempt > MAX_ATTEMPTS // 2:
            level = rng.randint(0, 2)
        spec = FAMILY_FUNCS[fam](rng, level)
        key = canonical_key(spec)
        if exclude and key in exclude:
            continue
        ev = _evaluate(spec)
        if ev is None:
            continue
        result, score = ev
        g = GeneratedPuzzle(
            family=fam,
            spec=spec,
            result=result,
            difficulty=score,
            question=render_question(spec),
            text=to_text(spec),
            key=key,
            seed=seed,
        )
        if difficulty is None or score.tier == difficulty:
            return g
        target = {"easy": 1.6, "medium": 3.0, "hard": 5.0}[difficulty]
        gap = abs(score.score - target)
        if best is None or gap < best[0]:
            best = (gap, g)
    if best is not None:
        return best[1]
    raise ValueError(f"could not generate a non-trivial {family} puzzle")


def generate_batch(
    family: str = "any",
    n: int = 10,
    *,
    difficulty: Difficulty | None = None,
    seed: int | None = None,
) -> Iterator[GeneratedPuzzle]:
    """``n`` distinct puzzles (no two share a canonical form)."""
    rng = random.Random(seed)
    seen: set[str] = set()
    produced = 0
    misses = 0
    while produced < n and misses < 20 * n + 50:
        g = generate(family, difficulty=difficulty, seed=rng.getrandbits(32), exclude=seen)
        if g.key in seen:
            misses += 1
            continue
        seen.add(g.key)
        produced += 1
        yield g
