"""The release, docs and playground helper scripts."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_playground  # noqa: E402
import gen_docs  # noqa: E402
import release_notes  # noqa: E402


def test_release_notes_sections():
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "First version" in release_notes.section("0.1.0", text)
    current = release_notes.section("1.0.0", text)
    assert "### Added" in current
    assert "[0.1.0]:" not in current
    release_notes.section("Unreleased", text)
    with pytest.raises(SystemExit):
        release_notes.section("9.9.9", text)


def test_release_notes_main(capsys):
    assert release_notes.main(["0.1.0"]) == 0
    assert "First version" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        release_notes.main([])


def test_fix_links():
    text = "[a](docs/stability.md) [b](ROADMAP.md) [c](https://x.org) [d](#top)"
    out = gen_docs._fix_links(text)
    assert "[a](stability.md)" in out
    assert f"[b]({gen_docs.REPO}ROADMAP.md)" in out
    assert "[c](https://x.org)" in out
    assert "[d](#top)" in out


def test_cookbook_covers_every_golden_puzzle():
    from ppe.library import GOLDEN

    page = gen_docs.cookbook()
    assert page.count("\n## ") == len(GOLDEN)
    assert "**Answer: 2/3**" in page


def test_build_playground(tmp_path):
    out = build_playground.build(tmp_path / "pg", "https://example.org/pyodide/")
    html = (out / "index.html").read_text(encoding="utf-8")
    assert '"backend": "pyodide"' in html
    assert "https://example.org/pyodide/" in html
    wheels = list(out.glob("*.whl"))
    assert len(wheels) == 1
    assert f'"wheel": "{wheels[0].name}"' in html
    assert (out / ".nojekyll").exists()
