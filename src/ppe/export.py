"""Export puzzles as an Anki deck.

Anki imports plain text files directly (File → Import). The file starts with header
lines that tell Anki the separator, that fields hold HTML, the note type, the deck and
which column holds the tags, so the import needs no settings::

    #separator:tab
    #html:true
    #notetype:Basic
    #deck:Probability puzzles
    #tags column:3

Each card's front is the question; the back is the exact answer, its decimal value and
the step-by-step explanation.
"""

from __future__ import annotations

import html
from collections.abc import Iterable
from typing import Any

from ppe.dsl.schema import PuzzleSpec

__all__ = ["anki_deck", "anki_note"]


def _field(s: str) -> str:
    """Escape for an HTML field and keep the line structure without raw tabs/newlines."""
    return html.escape(s).replace("\t", " ").replace("\r", "").replace("\n", "<br>")


def anki_note(puzzle: dict[str, Any]) -> str:
    """One tab-separated note for a puzzle dict (as from :func:`ppe.generate`'s ``to_dict``)."""
    from ppe.solve import explain

    spec = PuzzleSpec.model_validate(puzzle["spec"])
    expl = explain(spec)
    answer = puzzle.get("answer") or expl.answer or "undefined"
    value = puzzle.get("answer_float")
    back = f"<b>{_field(str(answer))}</b>"
    if value is not None and "/" in str(answer):
        back += f" ≈ {value:.4g}"
    steps = "".join(
        f"<p><i>{_field(s.title)}</i><br>{_field(s.text)}</p>" for s in expl.steps if s.text
    )
    back += f"<hr>{steps}"
    tags = ["ppe", str(puzzle.get("family", "puzzle"))]
    tier = (puzzle.get("difficulty") or {}).get("tier")
    if tier:
        tags.append(str(tier))
    if puzzle.get("date"):
        tags.append("daily")
    return "\t".join([_field(str(puzzle["question"])), back, " ".join(tags)])


def anki_deck(puzzles: Iterable[dict[str, Any]], deck: str = "Probability puzzles") -> str:
    """A complete Anki import file for ``puzzles``."""
    name = deck.replace("\n", " ").replace("\t", " ").strip() or "Probability puzzles"
    header = [
        "#separator:tab",
        "#html:true",
        "#notetype:Basic",
        f"#deck:{name}",
        "#tags column:3",
    ]
    return "\n".join(header + [anki_note(p) for p in puzzles]) + "\n"
