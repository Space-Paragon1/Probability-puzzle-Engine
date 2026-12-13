"""The ``ppe`` command line.

.. code-block:: console

    $ ppe solve examples/two_coins.json
    $ ppe solve --dice 2 "P(d1 + d2 == 7 | d1 != d2)"
    $ ppe explain examples/two_coins.json --format md
    $ ppe generate --family dice --difficulty hard -n 5 --format jsonl
    $ ppe library
    $ ppe markov --pattern HTH --pattern HHT
    $ ppe continuous "P(x + y < 1)" --var x=uniform:0:1 --var y=uniform:0:1
    $ ppe daily --answer
    $ ppe anki -n 50 -o deck.txt
    $ ppe serve --port 8000

Exit status: 0 on success, 1 when the puzzle cannot be solved, 2 for bad input.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, TextIO

from pydantic import ValidationError

from ppe import __version__
from ppe.core.monte_carlo import MonteCarloResult
from ppe.core.result import ExactSolveResult, SolverError, format_fraction
from ppe.dsl.schema import PuzzleSpec
from ppe.dsl.text import ParseError, apply_query, to_text

METHODS = ("auto", "exact", "enumeration", "symmetry", "dp", "monte_carlo", "mc")
FORMATS_GENERATE = ("text", "md", "jsonl", "json")


class CLIError(Exception):
    """A user-facing error; ``code`` is the exit status."""

    def __init__(self, message: str, code: int = 2) -> None:
        super().__init__(message)
        self.code = code


# ----------------------------------------------------------------------------- input


def _read_source(source: str) -> str:
    if source == "-":
        return sys.stdin.read()
    path = Path(source)
    if not path.is_file():
        raise CLIError(f"no such file: {source}")
    return path.read_text(encoding="utf-8")


def _looks_like_query(source: str) -> bool:
    head = source.lstrip()[:4].upper()
    return head.startswith(("P(", "E[", "VAR[", "DIST", "PMF["))


def load_puzzle(args: argparse.Namespace) -> PuzzleSpec:
    """Build the puzzle from a JSON file (or ``-``), a text query, or both."""
    from ppe.solve import parse

    source: str | None = args.puzzle
    query: str | None = getattr(args, "query", None)
    if source is not None and _looks_like_query(source) and not Path(source).exists():
        source, query = None, source
    try:
        if source is not None:
            data = json.loads(_read_source(source))
            spec = PuzzleSpec.model_validate(data)
            return apply_query(spec, query) if query else spec
        if query is None:
            raise CLIError("give a puzzle file, '-' for stdin, or a text query")
        if not (args.coins or args.dice):
            raise CLIError("a text query needs variables: pass --coins N and/or --dice N")
        return parse(query, coins=args.coins, dice=args.dice, sides=args.sides)
    except json.JSONDecodeError as exc:
        raise CLIError(f"invalid JSON: {exc}") from None
    except ValidationError as exc:
        lines = [f"  {'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()]
        raise CLIError("invalid puzzle:\n" + "\n".join(lines)) from None
    except ParseError as exc:
        raise CLIError(f"bad query: {exc}") from None


def _add_puzzle_args(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "puzzle",
        nargs="?",
        help="puzzle JSON file, '-' for stdin, or a text query such as 'P(c1 == H)'",
    )
    p.add_argument("-q", "--query", help="replace the puzzle's query with this text query")
    p.add_argument("--coins", type=int, default=0, metavar="N", help="add N fair coins c1..cN")
    p.add_argument("--dice", type=int, default=0, metavar="N", help="add N fair dice d1..dN")
    p.add_argument("--sides", type=int, default=6, help="sides per die (default 6)")


# ----------------------------------------------------------------------------- output


def _result_json(r: ExactSolveResult | MonteCarloResult) -> dict[str, Any]:
    from ppe.api.models import ExactResponse, MonteCarloResponse

    if isinstance(r, MonteCarloResult):
        return MonteCarloResponse.from_result(r).model_dump(mode="json")
    return ExactResponse.from_result(r).model_dump(mode="json")


def format_result(r: ExactSolveResult | MonteCarloResult, spec: PuzzleSpec) -> str:
    """A short human-readable answer."""
    lines = [to_text(spec)]
    if isinstance(r, MonteCarloResult):
        if r.estimate is None:
            lines.append("no sample satisfied the condition")
        else:
            lo, hi = r.confidence_interval or (r.estimate, r.estimate)
            label = "P" if r.kind == "probability" else "E"
            lines.append(
                f"{label} ≈ {r.estimate:.6g}  "
                f"({r.confidence_level:.0%} CI {lo:.6g} to {hi:.6g}, "
                f"{r.counts['trials']:,} samples)"
            )
        lines.extend(f"warning: {w}" for w in r.warnings)
    elif r.status != "ok":
        lines.append("undefined: the condition has probability 0")
    elif r.kind == "distribution":
        for value, p in r.distribution or ():
            lines.append(f"  {value!s:>8}  {format_fraction(p)}  ≈ {float(p):.6g}")
    else:
        label = {"probability": "P", "expectation": "E", "variance": "Var"}[r.kind]
        frac = r.fraction
        assert frac is not None
        exact = format_fraction(frac) or "0"
        if len(exact) > 60:
            exact = (
                f"a fraction with a {len(str(abs(frac.numerator)))}-digit numerator and a "
                f"{len(str(frac.denominator))}-digit denominator (see --json)"
            )
            lines.append(f"{label} ≈ {float(frac):.6g}, exactly {exact}")
        else:
            lines.append(f"{label} = {exact} ≈ {float(frac):.6g}")
    lines.append(f"method: {r.method} ({r.reason})" if r.reason else f"method: {r.method}")
    return "\n".join(lines)


# ----------------------------------------------------------------------------- commands


def cmd_solve(args: argparse.Namespace, out: TextIO) -> int:
    from ppe.solve import Method, solve

    spec = load_puzzle(args)
    method: Method = "monte_carlo" if args.method == "mc" else args.method
    try:
        result = solve(
            spec,
            method,
            max_states=args.max_states,
            n_samples=args.samples,
            seed=args.seed,
            confidence=args.confidence,
        )
    except SolverError as exc:
        raise CLIError(str(exc), code=1) from None
    except ValueError as exc:  # e.g. Monte Carlo asked for a distribution
        raise CLIError(str(exc), code=1) from None
    if args.json:
        out.write(json.dumps(_result_json(result), indent=2) + "\n")
    else:
        out.write(format_result(result, spec) + "\n")
    return 0


def cmd_explain(args: argparse.Namespace, out: TextIO) -> int:
    from ppe.solve import explain

    spec = load_puzzle(args)
    try:
        ex = explain(spec, max_states=args.max_states)
    except SolverError as exc:
        raise CLIError(str(exc), code=1) from None
    if args.format == "json":
        out.write(json.dumps(ex.to_dict(), indent=2, default=str) + "\n")
    elif args.format == "md":
        out.write(ex.to_markdown() + "\n")
    else:
        out.write(ex.to_text() + "\n")
    return 0


def _puzzle_markdown(i: int, item: dict[str, Any]) -> str:
    d = item["difficulty"]
    return (
        f"## {i}. {item['family'].replace('_', ' ').title()} ({d['tier']})\n\n"
        f"{item['question']}\n\n"
        f"`{item['text']}`\n\n"
        f"<details><summary>Answer</summary>\n\n**{item['answer']}**\n\n</details>\n"
    )


def cmd_generate(args: argparse.Namespace, out: TextIO) -> int:
    from ppe.generate import generate_batch

    try:
        batch = [
            g.to_dict()
            for g in generate_batch(args.family, args.n, difficulty=args.difficulty, seed=args.seed)
        ]
    except ValueError as exc:
        raise CLIError(str(exc)) from None
    if len(batch) < args.n:
        print(f"ppe: only {len(batch)} distinct puzzles found", file=sys.stderr)
    if args.format == "jsonl":
        for item in batch:
            out.write(json.dumps(item) + "\n")
    elif args.format == "json":
        out.write(json.dumps(batch, indent=2) + "\n")
    elif args.format == "md":
        out.write("# Probability puzzles\n\n")
        out.write("\n".join(_puzzle_markdown(i, it) for i, it in enumerate(batch, 1)))
    else:
        for i, item in enumerate(batch, 1):
            tier = item["difficulty"]["tier"]
            out.write(f"{i}. [{item['family']}, {tier}] {item['question']}\n")
            out.write(f"   {item['text']}\n   answer: {item['answer']}\n")
    return 0


def cmd_library(args: argparse.Namespace, out: TextIO) -> int:
    from ppe.library import GOLDEN, get

    if args.id:
        try:
            g = get(args.id)
        except KeyError:
            raise CLIError(f"no library puzzle {args.id!r}; run 'ppe library'") from None
        out.write(json.dumps(g.spec().model_dump(mode="json", exclude_none=True), indent=2))
        out.write("\n")
        return 0
    if args.json:
        out.write(json.dumps([g.to_dict() for g in GOLDEN], indent=2) + "\n")
        return 0
    width = max(len(g.id) for g in GOLDEN)
    for g in GOLDEN:
        out.write(f"{g.id:<{width}}  {g.answer:>14}  {g.title}\n")
    return 0


def _validation_message(exc: ValidationError) -> str:
    errs = exc.errors()
    return str(errs[0]["msg"]).removeprefix("Value error, ") if errs else str(exc)


def cmd_markov(args: argparse.Namespace, out: TextIO) -> int:
    from ppe.markov import ChainSpec, PatternSpec, solve_markov
    from ppe.service import MARKOV_ADAPTER

    spec: ChainSpec | PatternSpec
    try:
        if args.source:
            if args.pattern:
                raise CLIError("give a JSON file or --pattern, not both")
            try:
                data = json.loads(_read_source(args.source))
            except json.JSONDecodeError as exc:
                raise CLIError(f"not valid JSON: {exc}") from None
            spec = MARKOV_ADAPTER.validate_python(data)
        elif args.pattern:
            alphabet: dict[str, int | float | str]
            if args.die:
                alphabet = {str(i): 1 for i in range(1, args.die + 1)}
            else:
                alphabet = dict.fromkeys(args.alphabet, 1)
            spec = PatternSpec(alphabet=alphabet, patterns=args.pattern)
        else:
            raise CLIError("give a chain as a JSON file, or one or more --pattern")
        result = solve_markov(spec)
    except ValidationError as exc:
        raise CLIError(_validation_message(exc)) from None
    except SolverError as exc:
        raise CLIError(str(exc), code=1) from None
    if args.json:
        out.write(result.model_dump_json(indent=2) + "\n")
        return 0
    steps = result.expected_steps
    approx = f" ≈ {result.expected_steps_float:.6g}" if "/" in steps else ""
    out.write(f"Expected steps: {steps}{approx}\n")
    verb = "first" if isinstance(spec, PatternSpec) else "end in"
    for a, p in result.absorption.items():
        approx = f" ≈ {result.absorption_float[a]:.6g}" if "/" in p else ""
        label = f"P({a} {verb})" if verb == "first" else f"P(end in {a})"
        out.write(f"{label} = {p}{approx}\n")
    if result.equations:
        out.write("\nFirst-step equations (E[s] = expected steps left from state s):\n")
        for eq in result.equations:
            out.write(f"  {eq}\n")
    return 0


_DIST_PARAMS = {
    "uniform": ("low", "high"),
    "triangular": ("low", "mode", "high"),
    "normal": ("mean", "sd", "low", "high"),
    "exponential": ("rate", "high"),
    "beta": ("a", "b"),
}


def parse_var(text: str) -> tuple[str, dict[str, Any]]:
    """``x=normal:0:1`` → ``("x", {"dist": "normal", "mean": 0.0, "sd": 1.0})``."""
    name, sep, rest = text.partition("=")
    if not sep or not name.strip():
        raise CLIError(f"--var needs the form name=dist[:params], not {text!r}")
    dist, *params = rest.split(":")
    if dist not in _DIST_PARAMS:
        raise CLIError(f"unknown distribution {dist!r}; choose from {', '.join(_DIST_PARAMS)}")
    keys = _DIST_PARAMS[dist]
    if len(params) > len(keys):
        raise CLIError(f"{dist} takes at most {len(keys)} parameters ({', '.join(keys)})")
    out: dict[str, Any] = {"dist": dist}
    for k, v in zip(keys, params, strict=False):
        try:
            out[k] = float(v)
        except ValueError:
            raise CLIError(f"{k} of {name.strip()!r} must be a number, not {v!r}") from None
    return name.strip(), out


def cmd_continuous(args: argparse.Namespace, out: TextIO) -> int:
    from ppe.continuous import ContinuousSpec, solve_continuous

    try:
        if args.source.lstrip()[:2].upper() in ("P(", "E("):
            if not args.var:
                raise CLIError("give each variable with --var, e.g. --var x=uniform:0:1")
            spec = ContinuousSpec.model_validate(
                {
                    "variables": dict(parse_var(v) for v in args.var),
                    "query": args.source,
                    "bins": args.bins,
                }
            )
        else:
            try:
                data = json.loads(_read_source(args.source))
            except json.JSONDecodeError as exc:
                raise CLIError(f"not valid JSON: {exc}") from None
            if args.bins:
                data["bins"] = args.bins
            spec = ContinuousSpec.model_validate(data)
        result = solve_continuous(spec)
    except ValidationError as exc:
        raise CLIError(_validation_message(exc)) from None
    except SolverError as exc:
        raise CLIError(str(exc), code=1) from None
    if args.json:
        out.write(result.model_dump_json(indent=2) + "\n")
        return 0
    out.write(f"{spec.query.strip()} ≈ {result.estimate:.6g} (± {result.error_estimate:.1e})\n")
    out.write(f"{result.bins} bins per variable, {result.grid_points:,} grid points\n")
    return 0


def cmd_daily(args: argparse.Namespace, out: TextIO) -> int:
    from ppe.daily import daily_puzzle

    try:
        p = daily_puzzle(args.date)
    except ValueError as exc:
        raise CLIError(str(exc)) from None
    if args.json:
        out.write(json.dumps(p, indent=2) + "\n")
        return 0
    tier = p["difficulty"]["tier"]
    family = p["family"].replace("_", " ")
    out.write(f"Puzzle #{p['number']} for {p['date']} ({family}, {tier})\n\n")
    out.write(f"{p['question']}\n\n  {p['text']}\n")
    if args.answer:
        out.write(f"\nAnswer: {p['answer']}\n")
    else:
        out.write("\nRun 'ppe daily --answer' to see the answer.\n")
    return 0


def cmd_anki(args: argparse.Namespace, out: TextIO) -> int:
    from ppe.service import MAX_ANKI_CARDS, anki

    if not 1 <= args.n <= MAX_ANKI_CARDS:
        raise CLIError(f"-n must be between 1 and {MAX_ANKI_CARDS}")
    try:
        deck = anki(
            "library" if args.library else "generated",
            args.family,
            args.n,
            args.difficulty,
            args.seed,
            args.deck,
        )
    except SolverError as exc:
        raise CLIError(str(exc)) from None
    if args.output:
        Path(args.output).write_text(deck["content"], encoding="utf-8")
        cards = deck["content"].count("\n") - 5
        print(
            f"wrote {cards} cards to {args.output}; import it in Anki with File → Import",
            file=sys.stderr,
        )
    else:
        out.write(deck["content"])
    return 0


def cmd_serve(args: argparse.Namespace, out: TextIO) -> int:  # pragma: no cover - runs a server
    import uvicorn

    uvicorn.run("ppe.api.main:app", host=args.host, port=args.port, reload=args.reload)
    return 0


# ----------------------------------------------------------------------------- parser


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ppe",
        description="Solve, explain and generate probability puzzles with exact answers.",
    )
    parser.add_argument("--version", action="version", version=f"ppe {__version__}")
    sub = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    p = sub.add_parser("solve", help="solve a puzzle")
    _add_puzzle_args(p)
    p.add_argument("-m", "--method", choices=METHODS, default="auto")
    p.add_argument("--samples", type=int, default=100_000, help="Monte Carlo samples")
    p.add_argument("--seed", type=int, default=None, help="Monte Carlo seed")
    p.add_argument("--confidence", type=float, default=0.95)
    p.add_argument("--max-states", type=int, default=None, help="exact solver state limit")
    p.add_argument("--json", action="store_true", help="print the full result as JSON")
    p.set_defaults(func=cmd_solve)

    p = sub.add_parser("explain", help="solve exactly and explain step by step")
    _add_puzzle_args(p)
    p.add_argument("-f", "--format", choices=("text", "md", "json"), default="text")
    p.add_argument("--max-states", type=int, default=None)
    p.set_defaults(func=cmd_explain)

    from ppe.generate import FAMILIES

    p = sub.add_parser("generate", help="generate puzzles")
    p.add_argument("--family", choices=("any", *sorted(FAMILIES)), default="any")
    p.add_argument("--difficulty", choices=("easy", "medium", "hard"), default=None)
    p.add_argument("-n", type=int, default=10, help="how many (default 10)")
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("-f", "--format", choices=FORMATS_GENERATE, default="text")
    p.set_defaults(func=cmd_generate)

    p = sub.add_parser("library", help="list the golden puzzles, or print one as JSON")
    p.add_argument("id", nargs="?", help="print this puzzle's spec")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_library)

    p = sub.add_parser("markov", help="Markov chains and waiting-for-a-pattern puzzles")
    p.add_argument("source", nargs="?", help="a chain or pattern puzzle as a JSON file, or -")
    p.add_argument("--pattern", action="append", help="a pattern to wait for (repeatable)")
    p.add_argument("--alphabet", default="HT", help="symbols, equally likely (default HT)")
    p.add_argument("--die", type=int, default=None, help="use the faces of an N-sided die")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_markov)

    p = sub.add_parser("continuous", help="continuous distributions, solved on a grid")
    p.add_argument("source", help='a query such as "P(x + y < 1)", or a JSON file')
    p.add_argument(
        "--var",
        action="append",
        help="name=dist[:params]: uniform:low:high, triangular:low:mode:high, "
        "normal:mean:sd[:low:high], exponential:rate[:high], beta:a:b",
    )
    p.add_argument("--bins", type=int, default=None, help="bins per variable")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_continuous)

    p = sub.add_parser("daily", help="the puzzle of the day")
    p.add_argument("--date", default=None, help="YYYY-MM-DD (default: today, UTC)")
    p.add_argument("--answer", action="store_true", help="show the answer")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_daily)

    p = sub.add_parser("anki", help="export puzzles as an Anki import file")
    p.add_argument("--library", action="store_true", help="use the golden library")
    p.add_argument("--family", choices=("any", *sorted(FAMILIES)), default="any")
    p.add_argument("--difficulty", choices=("easy", "medium", "hard"), default=None)
    p.add_argument("-n", type=int, default=20, help="how many cards (default 20)")
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--deck", default="Probability puzzles", help="Anki deck name")
    p.add_argument("-o", "--output", default=None, help="write to this file")
    p.set_defaults(func=cmd_anki)

    p = sub.add_parser("serve", help="run the web UI and REST API")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--reload", action="store_true")
    p.set_defaults(func=cmd_serve)
    return parser


def main(argv: Sequence[str] | None = None, out: TextIO | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "n", 1) < 1:
        parser.error("-n must be at least 1")
    try:
        code: int = args.func(args, out or sys.stdout)
    except CLIError as exc:
        print(f"ppe: error: {exc}", file=sys.stderr)
        return exc.code
    except BrokenPipeError:  # pragma: no cover - e.g. piping into head
        return 0
    return code


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
