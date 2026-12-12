"""Measure solver throughput at several sizes and print a Markdown table.

Usage::

    python -m benchmarks.run            # full run (about a minute)
    python -m benchmarks.run --quick    # smaller sizes, for CI smoke tests
    python -m benchmarks.run --json     # machine-readable output

Exact solvers report *states per second*: the size of the full state space divided by
the wall time, so DP and symmetry reduction show how many assignments they account for
without visiting them. Monte Carlo reports samples per second for each engine.
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any

from ppe import __version__, parse
from ppe.core.exact import solve_exact
from ppe.core.monte_carlo import solve_monte_carlo
from ppe.core.result import format_count
from ppe.library import get

try:
    import numpy  # noqa: F401

    HAVE_NUMPY = True
except ImportError:  # pragma: no cover
    HAVE_NUMPY = False


@dataclass
class Row:
    group: str
    case: str
    method: str
    size: int  # full state space, or samples for Monte Carlo
    seconds: float
    answer: str

    @property
    def rate(self) -> float:
        return self.size / self.seconds if self.seconds else float("inf")


def _best_of(fn: Callable[[], Any], repeat: int) -> tuple[float, Any]:
    best, out = float("inf"), None
    for _ in range(repeat):
        t = time.perf_counter()
        out = fn()
        best = min(best, time.perf_counter() - t)
    return best, out


def exact_cases(quick: bool) -> list[tuple[str, str, Any, str]]:
    coins = (10, 14) if quick else (10, 14, 18)
    dice = (4, 5) if quick else (4, 6, 7)
    cases: list[tuple[str, str, Any, str]] = []
    for n in coins:
        q = f"P(count(c1..c{n} == H) >= {n // 2} | c1 == H)"
        cases.append(("enumeration", f"{n} coins", parse(q, coins=n), "enumeration"))
    for n in dice:
        q = f"P(d1 > d2 | sum(d1..d{n}) >= {4 * n})"
        cases.append(
            ("enumeration", f"{n} dice, d1 > d2 given sum", parse(q, dice=n), "enumeration")
        )
    sym = (8, 12) if quick else (8, 12, 16)
    for n in sym:
        q = f"P(count(d1..d{n} == 6) >= 2 | max(d1..d{n}) >= 5)"
        cases.append(("symmetry", f"{n} dice, count of sixes", parse(q, dice=n), "symmetry"))
    for n in (30, 100) if quick else (30, 100, 300):
        q = f"P(sum(d1..d{n}) >= {4 * n})"
        cases.append(("dp", f"{n}d6 sum", parse(q, dice=n), "dp"))
    cases.append(("cards", "poker: full house", get("poker-full-house").spec(), "auto"))
    cases.append(("cards", "poker: flush", get("poker-flush").spec(), "auto"))
    return cases


def run_exact(quick: bool, repeat: int) -> list[Row]:
    rows = []
    for group, case, spec, method in exact_cases(quick):
        secs, r = _best_of(lambda s=spec, m=method: solve_exact(s, method=m), repeat)
        answer = f"{float(r.fraction):.6g}" if r.fraction is not None else "-"
        rows.append(Row(group, case, r.method, spec.state_space_size(), secs, answer))
    return rows


def run_mc(quick: bool, repeat: int) -> list[Row]:
    sizes = (20_000,) if quick else (20_000, 200_000)
    engines = ["python"] + (["numpy"] if HAVE_NUMPY else [])
    rows = []
    for pid in ("de-mere-double-six", "poker-flush", "disease-test"):
        spec = get(pid).spec()
        for n in sizes:
            for eng in engines:
                secs, r = _best_of(
                    lambda s=spec, n=n, e=eng: solve_monte_carlo(s, n, seed=1, engine=e), repeat
                )
                rows.append(
                    Row("monte carlo", f"{pid} ({r.sampler})", eng, n, secs, f"{r.estimate:.4g}")
                )
    return rows


def markdown(rows: list[Row]) -> str:
    out = [
        "| Group | Case | Method | States / samples | Time | Throughput | Answer |",
        "|---|---|---|---:|---:|---:|---:|",
    ]
    for r in rows:
        unit = "samples/s" if r.group == "monte carlo" else "states/s"
        out.append(
            f"| {r.group} | {r.case} | {r.method} | {format_count(r.size)} | "
            f"{r.seconds * 1000:,.1f} ms | {_rate(r.rate)} {unit} | {r.answer} |"
        )
    return "\n".join(out)


def _rate(x: float) -> str:
    if x >= 1e15:
        return format_count(int(x))
    for scale, suffix in ((1e12, "T"), (1e9, "G"), (1e6, "M"), (1e3, "k")):
        if x >= scale:
            return f"{x / scale:.1f}{suffix}"
    return f"{x:.0f}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--quick", action="store_true", help="smaller sizes")
    ap.add_argument("--json", action="store_true", help="print JSON instead of Markdown")
    ap.add_argument(
        "--repeat", type=int, default=None, help="best of N runs (default 3, 1 if --quick)"
    )
    args = ap.parse_args(argv)
    repeat = args.repeat or (1 if args.quick else 3)
    rows = run_exact(args.quick, repeat) + run_mc(args.quick, repeat)
    env = {
        "ppe": __version__,
        "python": platform.python_version(),
        "machine": platform.machine(),
        "numpy": HAVE_NUMPY,
    }
    if args.json:
        print(
            json.dumps({"env": env, "rows": [asdict(r) | {"rate": r.rate} for r in rows]}, indent=2)
        )
    else:
        print(f"ppe {env['ppe']}, Python {env['python']} on {env['machine']}\n")
        print(markdown(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
