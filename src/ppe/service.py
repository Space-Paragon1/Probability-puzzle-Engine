"""The operations behind the REST API, without the web framework.

Each function takes plain values and returns the typed response models of
:mod:`ppe.api.models`. The FastAPI app wraps them in routes; the in-browser playground
(Pyodide) calls :func:`call`, which takes and returns JSON text in the same shapes as the
HTTP API, errors included.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any, Literal

from pydantic import TypeAdapter, ValidationError

from ppe import __version__
from ppe.api.models import (
    ExactResponse,
    ExplainResponse,
    MonteCarloResponse,
    ParseRequest,
    TextResponse,
)
from ppe.continuous import ContinuousResult, ContinuousSpec, solve_continuous
from ppe.core.exact import run_plan
from ppe.core.explanation import build_explanation
from ppe.core.model import Model
from ppe.core.monte_carlo import solve_monte_carlo
from ppe.core.planner import choose_plan
from ppe.core.result import SolverError
from ppe.daily import daily_puzzle
from ppe.dsl.schema import AndEvent, PuzzleSpec
from ppe.dsl.text import ParseError, apply_query, to_text
from ppe.export import anki_deck
from ppe.generate import FAMILIES, Difficulty, generate, generate_batch
from ppe.generate.render import render_question
from ppe.library import GOLDEN
from ppe.markov import ChainSpec, MarkovResult, MarkovSpec, PatternSpec, solve_markov
from ppe.solve import naive_result, solve_exact

ExactMethod = Literal["auto", "enumeration", "symmetry", "dp"]
SolveMethod = Literal["auto", "exact", "enumeration", "symmetry", "dp", "monte_carlo"]
Sampler = Literal["auto", "rejection", "likelihood_weighting"]


def solve(
    puzzle: PuzzleSpec,
    method: SolveMethod = "auto",
    *,
    trace: bool = False,
    max_trace: int = 50,
    n_samples: int = 100_000,
    confidence: float = 0.95,
    seed: int | None = None,
    max_seconds: float | None = None,
) -> ExactResponse | MonteCarloResponse:
    """Exact when feasible; with ``auto``, Monte Carlo when no exact method fits."""
    model = Model.from_spec(puzzle)
    reason_prefix = ""
    if method != "monte_carlo":
        exact_method: ExactMethod = "auto" if method == "exact" else method
        plan = choose_plan(model, puzzle, exact_method, allow_monte_carlo=method == "auto")
        if plan.method != "monte_carlo":
            r = run_plan(model, puzzle, plan, trace=trace, max_trace=max_trace)
            return ExactResponse.from_result(r)
        reason_prefix = plan.reason + "; "
    return monte_carlo(
        puzzle,
        n_samples=n_samples,
        confidence=confidence,
        seed=seed,
        max_seconds=max_seconds,
        reason_prefix=reason_prefix,
    )


def exact(
    puzzle: PuzzleSpec, method: ExactMethod = "auto", *, trace: bool = False, max_trace: int = 50
) -> ExactResponse:
    r = solve_exact(puzzle, trace=trace, max_trace=max_trace, method=method)
    return ExactResponse.from_result(r)


def monte_carlo(
    puzzle: PuzzleSpec,
    *,
    n_samples: int = 10_000,
    confidence: float = 0.95,
    seed: int | None = None,
    target_halfwidth: float | None = None,
    sampler: Sampler = "auto",
    max_seconds: float | None = None,
    reason_prefix: str = "",
) -> MonteCarloResponse:
    if puzzle.query_kind not in ("probability", "expectation"):
        raise SolverError(
            "method_not_applicable", "Monte Carlo supports probability and expectation queries"
        )
    r = solve_monte_carlo(
        puzzle,
        n_samples=n_samples,
        confidence=confidence,
        seed=seed,
        target_halfwidth=target_halfwidth,
        sampler=sampler,
        max_seconds=max_seconds,
    )
    resp = MonteCarloResponse.from_result(r)
    resp.reason = reason_prefix + resp.reason
    return resp


def explain(puzzle: PuzzleSpec, method: ExactMethod = "auto") -> ExplainResponse:
    r = solve_exact(puzzle, method=method)
    ex = build_explanation(puzzle, r, naive_result(puzzle))
    return ExplainResponse.build(r, ex, render_question(puzzle), to_text(puzzle))


def parse(req: ParseRequest) -> PuzzleSpec:
    if not req.variables and not req.draws:
        raise SolverError("invalid_puzzle", "give at least one variable or draw")
    base = PuzzleSpec.model_construct(
        variables=req.variables, draws=req.draws, constraints=[], query=AndEvent(args=[])
    )
    return apply_query(base, req.text)


def text(puzzle: PuzzleSpec) -> TextResponse:
    return TextResponse(text=to_text(puzzle), question=render_question(puzzle))


def generate_puzzle(
    family: str = "any", difficulty: Difficulty | None = None, seed: int | None = None
) -> dict[str, Any]:
    return generate(family, difficulty=difficulty, seed=seed).to_dict()


def families() -> dict[str, list[str]]:
    return {"families": sorted(FAMILIES), "difficulties": ["easy", "medium", "hard"]}


def library() -> list[dict[str, Any]]:
    return [g.to_dict() for g in GOLDEN]


MARKOV_ADAPTER: TypeAdapter[ChainSpec | PatternSpec] = TypeAdapter(MarkovSpec)

#: Most cards one Anki export may hold.
MAX_ANKI_CARDS = 200


def markov(spec: ChainSpec | PatternSpec) -> MarkovResult:
    return solve_markov(spec)


def continuous(spec: ContinuousSpec) -> ContinuousResult:
    return solve_continuous(spec)


def daily(day: str | None = None) -> dict[str, Any]:
    try:
        return daily_puzzle(day)
    except ValueError as exc:
        raise SolverError("invalid_date", str(exc)) from None


def anki(
    source: Literal["generated", "library"] = "generated",
    family: str = "any",
    count: int = 20,
    difficulty: Difficulty | None = None,
    seed: int | None = None,
    deck: str = "Probability puzzles",
) -> dict[str, str]:
    """An Anki import file: ``{"filename": ..., "content": ...}``."""
    if not 1 <= count <= MAX_ANKI_CARDS:
        raise SolverError("invalid_request", f"count must be between 1 and {MAX_ANKI_CARDS}")
    if source == "library":
        puzzles = [g.to_dict() for g in GOLDEN][:count]
    else:
        try:
            batch = generate_batch(family, count, difficulty=difficulty, seed=seed)
            puzzles = [g.to_dict() for g in batch]
        except ValueError as exc:
            raise SolverError("invalid_request", str(exc)) from None
    return {"filename": "ppe-anki.txt", "content": anki_deck(puzzles, deck)}


def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


# ── Errors ────────────────────────────────────────────────────────────────────


def _clean_msg(msg: str) -> str:
    return msg.removeprefix("Value error, ")


def validation_details(errors: list[Any]) -> list[dict[str, Any]]:
    return [
        {"loc": [str(x) for x in e.get("loc", ())], "message": _clean_msg(str(e.get("msg", "")))}
        for e in errors
    ]


def error_body(
    code: str, message: str, details: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "details": details or []}}


def error_response(exc: Exception) -> tuple[int, dict[str, Any]]:
    """HTTP status and body for an exception raised by one of the operations."""
    if isinstance(exc, SolverError):
        status = 504 if exc.code == "timeout" else 422
        return status, error_body(exc.code, str(exc))
    if isinstance(exc, ParseError):
        return 422, error_body("parse_error", str(exc), [{"loc": ["text"], "message": str(exc)}])
    if isinstance(exc, ValidationError):
        details = validation_details(exc.errors())
        message = str(details[0]["message"]) if details else str(exc)
        return 422, error_body("invalid_puzzle", message, details)
    raise exc


# ── JSON dispatcher for the browser playground ───────────────────────────────


def _puzzle(args: dict[str, Any]) -> PuzzleSpec:
    return PuzzleSpec.model_validate(args.pop("puzzle"))


def _dump(result: Any) -> Any:
    if isinstance(result, PuzzleSpec):
        return result.model_dump(mode="json", exclude_none=True)
    return result.model_dump(mode="json") if hasattr(result, "model_dump") else result


OPERATIONS: dict[str, Callable[[dict[str, Any]], Any]] = {
    "solve": lambda a: solve(_puzzle(a), **a),
    "exact": lambda a: exact(_puzzle(a), **a),
    "monte_carlo": lambda a: monte_carlo(_puzzle(a), **a),
    "explain": lambda a: explain(_puzzle(a), **a),
    "parse": lambda a: parse(ParseRequest.model_validate(a)),
    "text": lambda a: text(_puzzle(a)),
    "generate": lambda a: generate_puzzle(**a),
    "families": lambda a: families(),
    "library": lambda a: library(),
    "health": lambda a: health(),
    "markov": lambda a: markov(MARKOV_ADAPTER.validate_python(a["puzzle"])),
    "continuous": lambda a: continuous(ContinuousSpec.model_validate(a["puzzle"])),
    "daily": lambda a: daily(**a),
    "anki": lambda a: anki(**a),
}


def call(operation: str, args_json: str = "{}") -> str:
    """Run ``operation`` with JSON arguments and return the response as JSON.

    The result is ``{"status": 200, "body": ...}`` on success, or the HTTP status and
    error body that the REST API would have sent.
    """
    try:
        fn = OPERATIONS[operation]
    except KeyError:
        return json.dumps(
            {"status": 404, "body": error_body("not_found", f"no operation {operation!r}")}
        )
    try:
        args = json.loads(args_json or "{}")
        if not isinstance(args, dict):
            raise TypeError("arguments must be a JSON object")
        body = _dump(fn(args))
        return json.dumps({"status": 200, "body": body})
    except (SolverError, ParseError, ValidationError) as exc:
        status, err = error_response(exc)
        return json.dumps({"status": status, "body": err})
    except (TypeError, ValueError) as exc:
        return json.dumps({"status": 422, "body": error_body("invalid_request", str(exc))})
