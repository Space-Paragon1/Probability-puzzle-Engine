"""FastAPI application: the REST API (``/v1``) and the web UI (``/``)."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import Body, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ppe import __version__, service
from ppe.api.models import (
    ErrorResponse,
    ExactResponse,
    ExplainResponse,
    Health,
    MonteCarloResponse,
    ParseRequest,
    TextResponse,
)
from ppe.continuous import ContinuousResult, ContinuousSpec
from ppe.core.result import SolverError
from ppe.dsl.schema import PuzzleSpec
from ppe.dsl.text import ParseError
from ppe.generate import Difficulty
from ppe.markov import ChainSpec, MarkovResult, PatternSpec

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
    {
        "name": "beyond",
        "description": "Markov chains, continuous distributions, the daily puzzle and Anki export.",
    },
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
    return JSONResponse(status_code=status, content=service.error_body(code, message, details))


@app.exception_handler(RequestValidationError)
async def _validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    details = service.validation_details(list(exc.errors()))
    message = str(details[0]["message"]) if details else "invalid request"
    return _error(422, "invalid_puzzle", message, details)


@app.exception_handler(SolverError)
@app.exception_handler(ParseError)
@app.exception_handler(ValidationError)
async def _domain_handler(request: Request, exc: Exception) -> JSONResponse:
    status, body = service.error_response(exc)
    return JSONResponse(status_code=status, content=body)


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
    except (TimeoutError, asyncio.TimeoutError) as exc:  # distinct classes on 3.10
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

ExactMethodParam = service.ExactMethod
SolveMethodParam = service.SolveMethod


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
    result: ExactResponse | MonteCarloResponse = await _run(
        service.solve,
        puzzle,
        method,
        trace=trace,
        max_trace=max_trace,
        n_samples=n_samples,
        confidence=confidence,
        seed=seed,
        max_seconds=REQUEST_TIMEOUT / 2,
    )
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
    result: ExactResponse = await _run(
        service.exact, puzzle, method, trace=trace, max_trace=max_trace
    )
    return result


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
    sampler: service.Sampler = "auto",
) -> MonteCarloResponse:
    result: MonteCarloResponse = await _run(
        service.monte_carlo,
        puzzle,
        n_samples=n_samples,
        confidence=confidence,
        seed=seed,
        target_halfwidth=target_halfwidth,
        sampler=sampler,
        max_seconds=REQUEST_TIMEOUT / 2,
    )
    return result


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
    result: ExplainResponse = await _run(service.explain, puzzle, method)
    return result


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
    return service.parse(req)


@app.post(
    "/v1/text",
    tags=["puzzles"],
    summary="Render a puzzle as text syntax and as an English question",
    response_model=TextResponse,
    responses=ERRORS,
)
def text_endpoint(puzzle: PuzzleSpec) -> TextResponse:
    return service.text(puzzle)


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
    return service.generate_puzzle(family, difficulty, seed)


@app.get("/v1/generate", tags=["puzzles"], summary="List generator families")
def families_endpoint() -> dict[str, list[str]]:
    return service.families()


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
    return service.library()


# ── Beyond discrete puzzles ──────────────────────────────────────────────────


@app.post(
    "/v1/markov",
    tags=["beyond"],
    summary="Absorbing Markov chains and waiting-for-a-pattern puzzles, solved exactly",
    response_model=MarkovResult,
    responses=ERRORS,
)
async def markov_endpoint(
    spec: Annotated[ChainSpec | PatternSpec, Body(discriminator="kind")],
) -> MarkovResult:
    result: MarkovResult = await _run(service.markov, spec)
    return result


@app.post(
    "/v1/continuous",
    tags=["beyond"],
    summary="Bounded continuous distributions, solved on a refined grid",
    response_model=ContinuousResult,
    responses=ERRORS,
)
async def continuous_endpoint(spec: ContinuousSpec) -> ContinuousResult:
    result: ContinuousResult = await _run(service.continuous, spec)
    return result


@app.get(
    "/v1/daily",
    tags=["beyond"],
    summary="The puzzle of the day (the same for everyone on a given date)",
    responses=ERRORS,
)
def daily_endpoint(
    date: Annotated[str | None, Query(description="YYYY-MM-DD; default today (UTC)")] = None,
) -> dict[str, Any]:
    return service.daily(date)


@app.get(
    "/v1/export/anki",
    tags=["beyond"],
    summary="Download puzzles as an Anki import file",
    response_class=PlainTextResponse,
    responses=ERRORS,
)
def anki_endpoint(
    source: Literal["generated", "library"] = "generated",
    family: Literal[
        "coins", "dice", "cards", "urns", "bayes", "streaks", "expected_value", "any"
    ] = "any",
    count: Annotated[int, Query(ge=1, le=service.MAX_ANKI_CARDS)] = 20,
    difficulty: Difficulty | None = None,
    seed: int | None = None,
) -> PlainTextResponse:
    out = service.anki(source, family, count, difficulty, seed)
    return PlainTextResponse(
        out["content"],
        headers={"Content-Disposition": f'attachment; filename="{out["filename"]}"'},
    )


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    return Response(status_code=204)


__all__ = ["app"]
