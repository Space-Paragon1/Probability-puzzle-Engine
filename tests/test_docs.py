"""The examples in the docs are true."""

from __future__ import annotations

import re
from fractions import Fraction
from pathlib import Path

import pytest

from ppe import parse, solve

DOCS = Path(__file__).resolve().parents[1] / "docs"
ROW = re.compile(r"^\| `(?P<q>.+)` \| (?P<n>\d+) (?P<kind>coins|dice) \| (?P<a>[-\d/]+) \|$")


def _rows() -> list[tuple[str, int, str, str]]:
    out = []
    for line in (DOCS / "text-syntax.md").read_text(encoding="utf-8").splitlines():
        m = ROW.match(line)
        if m:
            out.append((m["q"].replace("\\|", "|"), int(m["n"]), m["kind"], m["a"]))
    return out


def test_examples_table_is_found():
    assert len(_rows()) >= 20


@pytest.mark.parametrize(("query", "n", "kind", "answer"), _rows())
def test_text_syntax_examples(query, n, kind, answer):
    spec = parse(query, coins=n) if kind == "coins" else parse(query, dice=n)
    assert solve(spec).fraction == Fraction(answer)
