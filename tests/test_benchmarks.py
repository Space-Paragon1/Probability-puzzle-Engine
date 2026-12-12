"""The benchmark script runs and reports every case."""

from __future__ import annotations

import json

from benchmarks.run import _rate, main


def test_quick_benchmark_json(capsys):
    assert main(["--quick", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    methods = {r["method"] for r in data["rows"]}
    assert {"enumeration", "symmetry", "dp", "python"} <= methods
    assert all(r["seconds"] > 0 for r in data["rows"])


def test_quick_benchmark_markdown(capsys):
    assert main(["--quick"]) == 0
    out = capsys.readouterr().out
    assert "| Group | Case |" in out
    assert "states/s" in out


def test_rate_units():
    assert _rate(12) == "12"
    assert _rate(1500) == "1.5k"
    assert _rate(2.5e13) == "25.0T"
    assert "10^" in _rate(1e20)
