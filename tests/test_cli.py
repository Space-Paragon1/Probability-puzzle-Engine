"""The ``ppe`` command line."""

from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from ppe import __version__
from ppe.cli import main
from ppe.core.result import format_count

ROOT = Path(__file__).resolve().parents[1]
TWO_COINS = str(ROOT / "examples" / "two_coins.json")


def run(*argv: str) -> tuple[int, str]:
    out = io.StringIO()
    code = main(list(argv), out=out)
    return code, out.getvalue()


def test_version(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.strip() == f"ppe {__version__}"


def test_module_entry_point():
    proc = subprocess.run(
        [sys.executable, "-m", "ppe", "solve", "--coins", "2", "P(c1 == H | c2 == H)"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "P = 1/2" in proc.stdout


def test_solve_file():
    code, out = run("solve", TWO_COINS)
    assert code == 0
    assert "P = 1/3" in out
    assert "method: enumeration" in out


def test_solve_file_json():
    code, out = run("solve", TWO_COINS, "--json")
    assert code == 0
    data = json.loads(out)
    assert data["fraction"] == "1/3"
    assert data["method"] == "enumeration"


def test_solve_file_with_query_override():
    code, out = run("solve", TWO_COINS, "-q", "P(c1 == H)")
    assert code == 0
    assert "P = 1/2" in out


def test_solve_stdin(monkeypatch):
    monkeypatch.setattr("sys.stdin", io.StringIO(Path(TWO_COINS).read_text()))
    code, out = run("solve", "-")
    assert code == 0
    assert "1/3" in out


def test_solve_text_query():
    code, out = run("solve", "--dice", "2", "P(d1 + d2 == 7 | d1 != d2)")
    assert code == 0
    assert "P = 1/5" in out


def test_solve_query_option_without_file():
    code, out = run("solve", "--dice", "2", "-q", "E[d1 + d2]")
    assert code == 0
    assert "E = 7" in out


def test_solve_distribution():
    code, out = run("solve", "--dice", "2", "Dist[max(d1, d2)]")
    assert code == 0
    assert "11/36" in out


def test_solve_variance():
    code, out = run("solve", "--coins", "4", "Var[count(c1..c4 == H)]")
    assert code == 0
    assert "Var = 1" in out


def test_solve_large_dp_shortens_numbers():
    code, out = run("solve", "--dice", "100", "P(sum(d1..d100) >= 400)")
    assert code == 0
    assert "75-digit numerator" in out
    assert "10^77" in out
    assert "method: dp" in out


def test_solve_monte_carlo():
    code, out = run(
        "solve", "--dice", "2", "-m", "mc", "--seed", "1", "--samples", "5000", "P(d1 == d2)"
    )
    assert code == 0
    assert "P ≈" in out
    assert "95% CI" in out


def test_solve_monte_carlo_json_and_expectation():
    code, out = run(
        "solve",
        "--dice",
        "2",
        "-m",
        "monte_carlo",
        "--seed",
        "1",
        "--samples",
        "5000",
        "--json",
        "E[d1]",
    )
    assert code == 0
    data = json.loads(out)
    assert data["kind"] == "expectation"
    assert 3.3 < data["value"] < 3.7


def test_solve_monte_carlo_no_samples():
    code, out = run(
        "solve", "--dice", "2", "-m", "mc", "--samples", "2000", "P(d1 == 1 | d1 + d2 > 12)"
    )
    assert code == 0
    assert "no sample satisfied" in out


def test_solve_undefined_condition():
    code, out = run("solve", "--dice", "2", "P(d1 == 1 | d1 + d2 > 12)")
    assert code == 0
    assert "undefined" in out


def test_solve_too_large_exact_is_exit_1(capsys):
    code, _ = run(
        "solve",
        "--dice",
        "12",
        "-m",
        "enumeration",
        "--max-states",
        "1000",
        "P(all_distinct(d1..d12))",
    )
    assert code == 1
    assert "ppe: error:" in capsys.readouterr().err


def test_mc_distribution_is_exit_1(capsys):
    code, _ = run("solve", "--dice", "2", "-m", "mc", "Dist[d1]")
    assert code == 1
    assert "Monte Carlo" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (["solve", "missing.json"], "no such file"),
        (["solve"], "give a puzzle file"),
        (["solve", "P(c1 == H)"], "needs variables"),
        (["solve", "--coins", "2", "P(c3 == H)"], "unknown name 'c3'"),
        (["solve", "--coins", "2", "P(c1 == )"], "bad query"),
    ],
)
def test_bad_input_is_exit_2(capsys, argv, message):
    code, _ = run(*argv)
    assert code == 2
    assert message in capsys.readouterr().err


def test_invalid_json_and_invalid_spec(tmp_path, capsys):
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    assert run("solve", str(bad))[0] == 2
    assert "invalid JSON" in capsys.readouterr().err
    wrong = tmp_path / "wrong.json"
    wrong.write_text(json.dumps({"variables": [], "query": {"type": "nope"}}))
    assert run("solve", str(wrong))[0] == 2
    assert "invalid puzzle" in capsys.readouterr().err


@pytest.mark.parametrize("fmt", ["text", "md", "json"])
def test_explain_formats(fmt):
    code, out = run("explain", TWO_COINS, "-f", fmt)
    assert code == 0
    if fmt == "json":
        steps = json.loads(out)["steps"]
        assert any(s["kind"] == "result" for s in steps)
    else:
        assert "1/3" in out


def test_explain_too_large_is_exit_1():
    code, _ = run("explain", "--dice", "12", "--max-states", "10", "P(all_distinct(d1..d12))")
    assert code == 1


@pytest.mark.parametrize("fmt", ["text", "md", "jsonl", "json"])
def test_generate_formats(fmt):
    code, out = run("generate", "--family", "dice", "-n", "3", "--seed", "7", "-f", fmt)
    assert code == 0
    if fmt == "jsonl":
        items = [json.loads(line) for line in out.splitlines()]
        assert len(items) == 3
        assert all(i["family"] == "dice" for i in items)
        assert len({i["text"] for i in items}) == 3
    elif fmt == "json":
        assert len(json.loads(out)) == 3
    elif fmt == "md":
        assert out.startswith("# Probability puzzles")
        assert out.count("<details>") == 3
    else:
        assert out.count("answer:") == 3


def test_generate_is_reproducible():
    assert (
        run("generate", "-n", "4", "--seed", "1")[1] == run("generate", "-n", "4", "--seed", "1")[1]
    )


def test_generate_difficulty():
    code, out = run("generate", "--difficulty", "easy", "-n", "2", "--seed", "2", "-f", "jsonl")
    assert code == 0
    assert all(json.loads(line)["difficulty"]["tier"] == "easy" for line in out.splitlines())


def test_generate_n_must_be_positive(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["generate", "-n", "0"])
    assert exc.value.code == 2


def test_generate_short_batch_warns(monkeypatch, capsys):
    gen = sys.modules["ppe.generate"]

    monkeypatch.setattr(gen, "generate_batch", lambda *a, **k: iter([]))
    code, _ = run("generate", "-n", "2")
    assert code == 0
    assert "only 0 distinct" in capsys.readouterr().err


def test_generate_value_error(monkeypatch, capsys):
    gen = sys.modules["ppe.generate"]

    def boom(*a, **k):
        raise ValueError("nope")

    monkeypatch.setattr(gen, "generate_batch", boom)
    assert run("generate")[0] == 2
    assert "nope" in capsys.readouterr().err


def test_library_list_and_get():
    code, out = run("library")
    assert code == 0
    assert "monty-hall" in out
    assert "2/3" in out
    code, out = run("library", "--json")
    assert any(p["id"] == "two-coins" for p in json.loads(out))
    code, out = run("library", "two-coins")
    assert json.loads(out)["schema_version"] == 1


def test_library_unknown(capsys):
    assert run("library", "nope")[0] == 2
    assert "no library puzzle" in capsys.readouterr().err


def test_library_puzzle_round_trips_through_solve(tmp_path):
    path = tmp_path / "mh.json"
    path.write_text(run("library", "monty-hall")[1])
    assert "P = 2/3" in run("solve", str(path))[1]


def test_format_count():
    assert format_count(1296) == "1,296"
    assert format_count(6**100) == "6.53 × 10^77"
    assert format_count(10**400) == "10^400"
