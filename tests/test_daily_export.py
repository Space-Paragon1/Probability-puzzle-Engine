"""Puzzle of the day, Anki export, and their service, API and CLI entry points."""

from __future__ import annotations

import io
import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ppe import service
from ppe.api.main import app
from ppe.cli import main
from ppe.daily import EPOCH, daily_puzzle, difficulty_for
from ppe.export import anki_deck, anki_note
from ppe.library import GOLDEN

client = TestClient(app)


def run(*argv: str) -> tuple[int, str]:
    out = io.StringIO()
    return main(list(argv), out=out), out.getvalue()


# ── Daily ────────────────────────────────────────────────────────────────────


def test_daily_is_deterministic_and_numbered() -> None:
    a = daily_puzzle("2026-12-20")
    assert a == daily_puzzle(date(2026, 12, 20))
    assert a["date"] == "2026-12-20"
    assert a["number"] == 8
    assert daily_puzzle(EPOCH)["number"] == 1
    assert daily_puzzle("2026-12-21")["question"] != a["question"]


def test_daily_difficulty_follows_the_weekday() -> None:
    assert difficulty_for(date(2026, 12, 14)) == "easy"  # Monday
    assert difficulty_for(date(2026, 12, 16)) == "medium"  # Wednesday
    assert difficulty_for(date(2026, 12, 19)) == "hard"  # Saturday


def test_daily_rotates_through_every_family() -> None:
    from ppe.generate import FAMILIES

    days = [date.fromordinal(EPOCH.toordinal() + i) for i in range(len(FAMILIES))]
    assert {daily_puzzle(d)["family"] for d in days} == set(FAMILIES)


def test_daily_defaults_to_today_and_rejects_bad_dates() -> None:
    assert daily_puzzle()["date"]
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        daily_puzzle("tomorrow")


# ── Anki ─────────────────────────────────────────────────────────────────────


def test_anki_note_escapes_html_and_tabs() -> None:
    p = GOLDEN[0].to_dict()
    p["question"] = "Is <b>this</b>\tsafe?\nYes"
    front, back, tags = anki_note(p).split("\t")
    assert front == "Is &lt;b&gt;this&lt;/b&gt; safe?<br>Yes"
    assert back.startswith("<b>")
    assert "<hr>" in back
    assert tags.startswith("ppe ")


def test_anki_deck_header_and_rows() -> None:
    deck = anki_deck([g.to_dict() for g in GOLDEN[:3]], deck="My\tdeck")
    lines = deck.splitlines()
    assert lines[:5] == [
        "#separator:tab",
        "#html:true",
        "#notetype:Basic",
        "#deck:My deck",
        "#tags column:3",
    ]
    assert len(lines) == 8
    assert all(line.count("\t") == 2 for line in lines[5:])


def test_anki_daily_tag_and_decimal() -> None:
    note = anki_note(daily_puzzle("2026-12-14"))
    assert note.endswith("daily")
    assert "≈" in note


# ── Service ──────────────────────────────────────────────────────────────────


def test_service_operations() -> None:
    out = json.loads(service.call("markov", json.dumps({"puzzle": {"patterns": ["HT"]}})))
    assert out == {"status": 422, "body": out["body"]}  # kind is required
    out = json.loads(
        service.call("markov", json.dumps({"puzzle": {"kind": "patterns", "patterns": ["HT"]}}))
    )
    assert out["body"]["expected_steps"] == "4"
    cont = {"variables": {"x": {"dist": "uniform"}}, "query": "P(x < 0.5)", "bins": 8}
    out = json.loads(service.call("continuous", json.dumps({"puzzle": cont})))
    assert out["body"]["estimate"] == pytest.approx(0.5)
    out = json.loads(service.call("daily", json.dumps({"day": "2026-12-14"})))
    assert out["body"]["number"] == 2
    out = json.loads(service.call("daily", json.dumps({"day": "2026-02-30"})))
    assert out["body"]["error"]["code"] == "invalid_date"
    out = json.loads(service.call("anki", json.dumps({"source": "library", "count": 2})))
    assert out["body"]["content"].count("\n") == 7


def test_service_anki_limits() -> None:
    with pytest.raises(service.SolverError, match="between"):
        service.anki(count=0)
    with pytest.raises(service.SolverError, match="unknown family"):
        service.anki(family="nope", count=1)
    deck = service.anki(family="coins", count=2, seed=4)
    assert deck["content"].count("\n") == 7


# ── API ──────────────────────────────────────────────────────────────────────


def test_api_routes() -> None:
    r = client.post("/v1/markov", json={"kind": "patterns", "patterns": ["HH", "TH"]})
    assert r.status_code == 200
    assert r.json()["absorption"] == {"HH": "1/4", "TH": "3/4"}
    r = client.post(
        "/v1/continuous",
        json={"variables": {"x": {"dist": "uniform"}}, "query": "E(x)", "bins": 16},
    )
    assert r.json()["estimate"] == pytest.approx(0.5)
    r = client.post("/v1/continuous", json={"variables": {"x": {}}, "query": "P(x <"})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "invalid_puzzle"
    r = client.get("/v1/daily", params={"date": "2026-12-15"})
    assert r.json()["number"] == 3
    assert client.get("/v1/daily", params={"date": "x"}).status_code == 422
    r = client.get("/v1/export/anki", params={"source": "library", "count": 4})
    assert r.headers["content-type"].startswith("text/plain")
    assert "attachment" in r.headers["content-disposition"]
    assert r.text.count("\n") == 9
    assert client.get("/v1/export/anki", params={"count": 1000}).status_code == 422


def test_api_markov_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    import time

    from ppe.api import main as api_main

    monkeypatch.setattr(api_main, "REQUEST_TIMEOUT", 0.05)
    monkeypatch.setattr(api_main.service, "markov", lambda *a, **k: time.sleep(0.5))
    r = client.post("/v1/markov", json={"kind": "patterns", "patterns": ["HH"]})
    assert r.status_code == 504


# ── CLI ──────────────────────────────────────────────────────────────────────


def test_cli_markov(tmp_path: Path) -> None:
    code, out = run("markov", "--pattern", "HTH", "--pattern", "HHT")
    assert code == 0
    assert "Expected steps: 6\n" in out
    assert "P(HHT first) = 2/3" in out
    code, out = run("markov", "--die", "6", "--pattern", "66", "--json")
    assert json.loads(out)["expected_steps"] == "42"
    chain = tmp_path / "c.json"
    chain.write_text(
        json.dumps({"kind": "chain", "transitions": {"a": {"a": 2, "b": 1}}, "start": "a"})
    )
    code, out = run("markov", str(chain))
    assert "Expected steps: 3" in out
    assert "P(end in b) = 1" in out
    code, out = run("markov", "--pattern", "HH", "--alphabet", "HTX", "--json")
    assert json.loads(out)["expected_steps"] == "12"


@pytest.mark.parametrize(
    ("argv", "code", "message"),
    [
        (["markov"], 2, "one or more --pattern"),
        (["markov", "x.json", "--pattern", "H"], 2, "not both"),
        (["markov", "--pattern", "HX"], 2, "not in the alphabet"),
        (["markov", "--pattern", "H", "--pattern", "HT"], 2, "contains"),
    ],
)
def test_cli_markov_errors(
    argv: list[str], code: int, message: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(*argv)[0] == code
    assert message in capsys.readouterr().err


def test_cli_markov_bad_files(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text("{nope")
    assert run("markov", str(bad))[0] == 2
    loop = tmp_path / "loop.json"
    loop.write_text(
        json.dumps({"kind": "chain", "transitions": {"a": {"b": 1}, "b": {"a": 1}}, "start": "a"})
    )
    assert run("markov", str(loop))[0] == 1
    assert "no absorbing state" in capsys.readouterr().err


def test_cli_continuous(tmp_path: Path) -> None:
    code, out = run(
        "continuous",
        "P(x + y < 1)",
        "--var",
        "x=uniform:0:1",
        "--var",
        "y=uniform",
        "--bins",
        "100",
    )
    assert code == 0
    assert out.startswith("P(x + y < 1) ≈ 0.49")
    assert "100 bins per variable, 10,000 grid points" in out
    code, out = run("continuous", "E(x)", "--var", "x=normal:1:2:0:3", "--json")
    assert 1.3 < json.loads(out)["estimate"] < 1.5
    spec = tmp_path / "s.json"
    spec.write_text(
        json.dumps({"variables": {"t": {"dist": "beta", "a": 2, "b": 2}}, "query": "E(t)"})
    )
    code, out = run("continuous", str(spec), "--bins", "64")
    assert "E(t) ≈ 0.5" in out


@pytest.mark.parametrize(
    ("argv", "code", "message"),
    [
        (["continuous", "P(x < 1)"], 2, "--var"),
        (["continuous", "P(x < 1)", "--var", "x"], 2, "name=dist"),
        (["continuous", "P(x < 1)", "--var", "x=gamma"], 2, "unknown distribution"),
        (["continuous", "P(x < 1)", "--var", "x=beta:1:2:3"], 2, "at most 2"),
        (["continuous", "P(x < 1)", "--var", "x=uniform:a"], 2, "must be a number"),
        (["continuous", "P(q < 1)", "--var", "x=uniform"], 2, "unknown name"),
        (["continuous", "P(x > 2 | x > 3)", "--var", "x=uniform"], 1, "probability 0"),
    ],
)
def test_cli_continuous_errors(
    argv: list[str], code: int, message: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(*argv)[0] == code
    assert message in capsys.readouterr().err


def test_cli_continuous_bad_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text("[")
    assert run("continuous", str(bad))[0] == 2
    assert "not valid JSON" in capsys.readouterr().err


def test_cli_daily(capsys: pytest.CaptureFixture[str]) -> None:
    code, out = run("daily", "--date", "2026-12-14")
    assert code == 0
    assert out.startswith("Puzzle #2 for 2026-12-14 (cards, easy)")
    assert "ppe daily --answer" in out
    _, out = run("daily", "--date", "2026-12-14", "--answer")
    assert "Answer: " in out
    _, out = run("daily", "--date", "2026-12-14", "--json")
    assert json.loads(out)["number"] == 2
    assert run("daily", "--date", "soon")[0] == 2
    assert "YYYY-MM-DD" in capsys.readouterr().err


def test_cli_anki(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out = run("anki", "--library", "-n", "3")
    assert code == 0
    assert out.count("\n") == 8
    target = tmp_path / "deck.txt"
    code, out = run("anki", "--family", "dice", "-n", "2", "--seed", "1", "-o", str(target))
    assert out == ""
    assert target.read_text(encoding="utf-8").count("\n") == 7
    assert "wrote 2 cards" in capsys.readouterr().err
    assert run("anki", "-n", "500")[0] == 2


def test_cli_anki_generation_failure(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def boom(*a: Any, **k: Any) -> Any:
        raise service.SolverError("invalid_request", "no puzzles")

    monkeypatch.setattr(service, "anki", boom)
    assert run("anki", "-n", "2")[0] == 2
    assert "no puzzles" in capsys.readouterr().err
