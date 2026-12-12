"""Small builders shared by the tests."""

from __future__ import annotations

from typing import Any

from ppe.dsl.schema import PuzzleSpec
from ppe.solve import parse

D6 = [str(i) for i in range(1, 7)]


def coins(n: int, **extra: Any) -> list[dict[str, Any]]:
    return [{"name": f"c{i}", "domain": ["H", "T"], **extra} for i in range(1, n + 1)]


def dice(n: int, sides: int = 6) -> list[dict[str, Any]]:
    dom = [str(i) for i in range(1, sides + 1)]
    return [{"name": f"d{i}", "domain": dom} for i in range(1, n + 1)]


def spec(
    variables: list[dict[str, Any]],
    query: dict[str, Any],
    *constraints: dict[str, Any],
    draws: list[dict[str, Any]] | None = None,
) -> PuzzleSpec:
    return PuzzleSpec.model_validate(
        {
            "variables": variables,
            "draws": draws or [],
            "constraints": list(constraints),
            "query": query,
        }
    )


def q(text: str, **kwargs: Any) -> PuzzleSpec:
    return parse(text, **kwargs)
