"""FastAPI application: the REST API (``/v1``) and the web UI (``/``)."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import Body, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ppe import __version__
from ppe.api.models import (
    ErrorResponse,
    ExactResponse,
    ExplainResponse,
    Health,
    MonteCarloResponse,
    ParseRequest,
    TextResponse,
)
from ppe.core.exact import run_plan
from ppe.core.explanation import build_explanation
from ppe.core.model import Model
from ppe.core.monte_carlo import solve_monte_carlo
from ppe.core.planner import choose_plan
from ppe.core.result import SolverError
from ppe.dsl.schema import AndEvent, PuzzleSpec
from ppe.dsl.text import ParseError, apply_query, to_text
from ppe.generate import FAMILIES, Difficulty, generate
from ppe.generate.render import render_question
from ppe.library import GOLDEN
from ppe.solve import naive_result, solve_exact

_STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

#: Largest accepted request body, in bytes.
MAX_BODY_BYTES = int(os.environ.get("PPE_MAX_BODY_BYTES", str(64 * 1024)))
#: Wall-clock budget for one solve, in seconds.
REQUEST_TIMEOUT = float(os.environ.get("PPE_REQUEST_TIMEOUT", "20"))

ERRORS: dict[int | str, dict[str, Any]] = {
    413: {"model": ErrorResponse, "description": "Request body too large"},
    422: {"model": ErrorResponse, "description": "Invalid or unsolvable puzzle"},
    504: {"model": ErrorResponse, "description": "The solve took too long"},
}

TAGS = [
    {"name": "solve", "description": "Exact and Monte Carlo solving."},
    {"name": "puzzles", "description": "Generation, the golden library and the text syntax."},
    {"name": "meta", "description": "Health and schema."},
]

app = FastAPI(
    title="Probability Puzzle Engine",
    version=__version__,
    description=(
        "Solve, generate and explain discrete probability puzzles with exact answers.\n\n"
        "Every route lives under `/v1`. Errors share one shape: "
        '`{"error": {"code", "message", "details"}}`.'
    ),
    openapi_tags=TAGS,
)


# ── Errors and limits ──────────────────────────────────────────────────────────


def _error(
    status: int, code: str, message: str, details: list[dict[str, Any]] | None = None
) -> JSONResponse:
    body = {"error": {"code": code, "message": message, "details": details or []}}
    return JSONResponse(status_code=status, content=body)


def _clean_msg(msg: str) -> str:
    return msg.removeprefix("Value error, ")


@app.exception_handler(RequestValidationError)
async def _validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    details: list[dict[str, Any]] = [
        {"loc": [str(x) for x in e.get("loc", ())], "message": _clean_msg(str(e.get("msg", "")))}
        for e in exc.errors()
    ]
    message = str(details[0]["message"]) if details else "invalid request"
    return _error(422, "invalid_puzzle", message, details)


@app.exception_handler(SolverError)
async def _solver_handler(request: Request, exc: SolverError) -> JSONResponse:
    return _error(422, exc.code, str(exc))


@app.exception_handler(ParseError)
async def _parse_handler(request: Request, exc: ParseError) -> JSONResponse:
    return _error(422, "parse_error", str(exc), [{"loc": ["text"], "message": str(exc)}])


@app.exception_handler(ValidationError)
async def _pydantic_handler(request: Request, exc: ValidationError) -> JSONResponse:
    details: list[dict[str, Any]] = [
        {"loc": [str(x) for x in e.get("loc", ())], "message": _clean_msg(str(e.get("msg", "")))}
        for e in exc.errors()
    ]
    message = str(details[0]["message"]) if details else str(exc)
    return _error(422, "invalid_puzzle", message, details)


class BodySizeLimit:
    """Reject request bodies larger than ``max_bytes`` with a 413."""

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers") or [])
        length = headers.get(b"content-length")
        if length is not None and length.isdigit() and int(length) > self.max_bytes:
            resp = _error(413, "request_too_large", f"request body exceeds {self.max_bytes} bytes")
            await resp(scope, receive, send)
            return
        # Buffer the body (it is small by construction) so an oversized stream is
        # rejected before the application starts parsing it.
        messages: list[Message] = []
        received = 0
        while True:
            message = await receive()
            messages.append(message)
            if message["type"] != "http.request":
                break
            received += len(message.get("body", b""))
            if received > self.max_bytes:
                resp = _error(
                    413, "request_too_large", f"request body exceeds {self.max_bytes} bytes"
                )
                await resp(scope, receive, send)
                return
            if not message.get("more_body", False):
                break

        async def replay() -> Message:
            if messages:
                return messages.pop(0)
            return await receive()

        await self.app(scope, replay, send)


app.add_middleware(BodySizeLimit, max_bytes=MAX_BODY_BYTES)


async def _run(fn: Any, *args: Any, **kwargs: Any) -> Any:
    """Run a blocking solve in a worker thread, with a timeout."""
    try:
        return await asyncio.wait_for(
            run_in_threadpool(fn, *args, **kwargs), timeout=REQUEST_TIMEOUT
        )
    except TimeoutError as exc:
        raise SolverError(
            "timeout",
            f"the solve took longer than {REQUEST_TIMEOUT:g} s; try Monte Carlo or a "
            "smaller puzzle",
        ) from exc


# ── UI ────────────────────────────────────────────────────────────────────────


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def serve_ui() -> str:
    return (_STATIC_DIR / "index.html").read_text(encoding="utf-8")


# ── Meta ──────────────────────────────────────────────────────────────────────


@app.get("/v1/health", tags=["meta"], response_model=Health)
@app.get("/health", include_in_schema=False, response_model=Health)
def health() -> Health:
    return Health(version=__version__)


@app.get("/v1/schema", tags=["meta"], summary="JSON Schema of the puzzle DSL")
def puzzle_schema() -> dict[str, Any]:
    return PuzzleSpec.model_json_schema()


# ── Solving ───────────────────────────────────────────────────────────────────

ExactMethodParam = Literal["auto", "enumeration", "symmetry", "dp"]
SolveMethodParam = Literal["auto", "exact", "enumeration", "symmetry", "dp", "monte_carlo"]


@app.post(
    "/v1/solve",
    tags=["solve"],
    summary="Solve with the best method (exact when feasible, else Monte Carlo)",
    response_model=ExactResponse | MonteCarloResponse,
    responses=ERRORS,
)
async def solve_auto(
    puzzle: PuzzleSpec,
    method: SolveMethodParam = "auto",
    trace: bool = False,
    max_trace: Annotated[int, Query(ge=1, le=500)] = 50,
    n_samples: Annotated[int, Query(ge=100, le=1_000_000)] = 100_000,
    confidence: Annotated[float, Query(gt=0.5, lt=1)] = 0.95,
    seed: int | None = None,
) -> ExactResponse | MonteCarloResponse:
    def work() -> ExactResponse | MonteCarloResponse:
        model = Model.from_spec(puzzle)
        if method == "monte_carlo":
            plan_method = "monte_carlo"
        else:
            exact_method: ExactMethodParam = "auto" if method == "exact" else method
            plan = choose_plan(model, puzzle, exact_method, allow_monte_carlo=method == "auto")
            plan_method = plan.method
            if plan.method != "monte_carlo":
                r = run_plan(model, puzzle, plan, trace=trace, max_trace=max_trace)
                return ExactResponse.from_result(r)
        mc = solve_monte_carlo(
            puzzle,
            n_samples=n_samples,
            confidence=confidence,
            seed=seed,
            max_seconds=REQUEST_TIMEOUT / 2,
        )
        resp = MonteCarloResponse.from_result(mc)
        if method == "auto" and plan_method == "monte_carlo":
            resp.reason = plan.reason + "; " + resp.reason
        return resp

    result: ExactResponse | MonteCarloResponse = await _run(work)
    return result


@app.post(
    "/v1/solve/exact",
    tags=["solve"],
    summary="Solve exactly (enumeration, symmetry reduction or DP)",
    response_model=ExactResponse,
    responses=ERRORS,
)
@app.post("/solve/exact", include_in_schema=False, response_model=ExactResponse)
async def solve_exact_endpoint(
    puzzle: PuzzleSpec,
    method: ExactMethodParam = "auto",
    trace: Annotated[bool, Query(description="Include sample states")] = False,
    max_trace: Annotated[int, Query(ge=1, le=500)] = 50,
) -> ExactResponse:
    r = await _run(solve_exact, puzzle, trace=trace, max_trace=max_trace, method=method)
    return ExactResponse.from_result(r)


@app.post(
    "/v1/solve/monte_carlo",
    tags=["solve"],
    summary="Estimate by Monte Carlo sampling",
    response_model=MonteCarloResponse,
    responses=ERRORS,
)
@app.post("/solve/monte_carlo", include_in_schema=False, response_model=MonteCarloResponse)
async def solve_mc_endpoint(
    puzzle: PuzzleSpec,
    n_samples: Annotated[int, Query(ge=100, le=1_000_000)] = 10_000,
    confidence: Annotated[float, Query(ge=0.5, le=0.999)] = 0.95,
    seed: int | None = None,
    target_halfwidth: Annotated[float | None, Query(gt=0, lt=0.5)] = None,
    sampler: Literal["auto", "rejection", "likelihood_weighting"] = "auto",
) -> MonteCarloResponse:
    if puzzle.query_kind not in ("probability", "expectation"):
        raise SolverError(
            "method_not_applicable", "Monte Carlo supports probability and expectation queries"
        )
    r = await _run(
        solve_monte_carlo,
        puzzle,
        n_samples=n_samples,
        confidence=confidence,
        seed=seed,
        target_halfwidth=target_halfwidth,
        sampler=sampler,
        max_seconds=REQUEST_TIMEOUT / 2,
    )
    return MonteCarloResponse.from_result(r)


@app.post(
    "/v1/explain",
    tags=["solve"],
    summary="Solve exactly and explain step by step",
    response_model=ExplainResponse,
    responses=ERRORS,
)
@app.post("/solve/explain", include_in_schema=False, response_model=ExplainResponse)
async def explain_endpoint(
    puzzle: PuzzleSpec, method: ExactMethodParam = "auto"
) -> ExplainResponse:
    def work() -> ExplainResponse:
        r = solve_exact(puzzle, method=method)
        naive = naive_result(puzzle)
        ex = build_explanation(puzzle, r, naive)
        return ExplainResponse.build(r, ex, render_question(puzzle), to_text(puzzle))

    resp: ExplainResponse = await _run(work)
    return resp


# ── Text syntax ───────────────────────────────────────────────────────────────


@app.post(
    "/v1/parse",
    tags=["puzzles"],
    summary="Compile a text query such as P(d1 + d2 == 7 | d1 != d2) to the JSON DSL",
    response_model=PuzzleSpec,
    response_model_exclude_none=True,
    responses=ERRORS,
)
def parse_endpoint(req: ParseRequest) -> PuzzleSpec:
    if not req.variables and not req.draws:
        raise SolverError("invalid_puzzle", "give at least one variable or draw")
    base = PuzzleSpec.model_construct(
        variables=req.variables, draws=req.draws, constraints=[], query=AndEvent(args=[])
    )
    return apply_query(base, req.text)


@app.post(
    "/v1/text",
    tags=["puzzles"],
    summary="Render a puzzle as text syntax and as an English question",
    response_model=TextResponse,
    responses=ERRORS,
)
def text_endpoint(puzzle: PuzzleSpec) -> TextResponse:
    return TextResponse(text=to_text(puzzle), question=render_question(puzzle))


# ── Generation and library ───────────────────────────────────────────────────


@app.get(
    "/v1/generate/{family}",
    tags=["puzzles"],
    summary="Generate a non-trivial puzzle with a difficulty score",
    responses=ERRORS,
)
def generate_endpoint(
    family: Literal["coins", "dice", "cards", "urns", "bayes", "streaks", "expected_value", "any"],
    difficulty: Difficulty | None = None,
    seed: int | None = None,
) -> dict[str, Any]:
    g = generate(family, difficulty=difficulty, seed=seed)
    return g.to_dict()


@app.get("/v1/generate", tags=["puzzles"], summary="List generator families")
def families_endpoint() -> dict[str, list[str]]:
    return {"families": sorted(FAMILIES), "difficulties": ["easy", "medium", "hard"]}


@app.get("/generate/coin", include_in_schema=False)
def gen_coin_legacy(
    n_coins: Annotated[int, Query(ge=1, le=20)] = 3, seed: int | None = None
) -> dict[str, Any]:
    from ppe.generate.coin_puzzles import generate_coin_puzzle

    return generate_coin_puzzle(n_coins=n_coins, rng_seed=seed).model_dump(
        mode="json", exclude_none=True
    )


@app.get("/generate/dice", include_in_schema=False)
def gen_dice_legacy(
    n_dice: Annotated[int, Query(ge=1, le=10)] = 2,
    n_sides: Annotated[int, Query(ge=2, le=20)] = 6,
    seed: int | None = None,
) -> dict[str, Any]:
    from ppe.generate.dice_puzzles import generate_dice_puzzle

    return generate_dice_puzzle(n_dice=n_dice, n_sides=n_sides, rng_seed=seed).model_dump(
        mode="json", exclude_none=True
    )


@app.get("/v1/library", tags=["puzzles"], summary="The golden puzzle library")
def library_endpoint() -> list[dict[str, Any]]:
    return [g.to_dict() for g in GOLDEN]


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    return Response(status_code=204)


__all__ = ["Body", "app"]
