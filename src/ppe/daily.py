"""Puzzle of the day: one deterministic puzzle per calendar date.

The date picks the family (a rotation through every family) and the difficulty (easy
on Monday and Tuesday, medium on Wednesday and Thursday, hard from Friday to Sunday),
and seeds the generator. Everyone who asks for the same date gets the same puzzle,
with no server or storage involved, so the browser playground can show it too.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from ppe.generate import FAMILIES, Difficulty, generate

__all__ = ["EPOCH", "daily_puzzle", "difficulty_for"]

EPOCH = date(2026, 12, 13)
"""Puzzle number 1. Earlier dates still work and get numbers below 1."""


def difficulty_for(day: date) -> Difficulty:
    return "easy" if day.weekday() < 2 else "medium" if day.weekday() < 4 else "hard"


def daily_puzzle(day: date | str | None = None) -> dict[str, Any]:
    """The puzzle for ``day`` (an ISO date string or :class:`date`; default: today, UTC)."""
    if day is None:
        day = datetime.now(timezone.utc).date()
    elif isinstance(day, str):
        try:
            day = date.fromisoformat(day)
        except ValueError:
            raise ValueError(f"{day!r} is not a date in the form YYYY-MM-DD") from None
    families = sorted(FAMILIES)
    family = families[day.toordinal() % len(families)]
    seed = day.year * 10_000 + day.month * 100 + day.day
    out = generate(family, difficulty=difficulty_for(day), seed=seed).to_dict()
    out["date"] = day.isoformat()
    out["number"] = (day - EPOCH).days + 1
    return out
