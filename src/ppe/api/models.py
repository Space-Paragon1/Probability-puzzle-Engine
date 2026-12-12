"""Typed request and response models for the REST API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from ppe.core.explanation import Explanation
from ppe.core.monte_carlo import MonteCarloResult
from ppe.core.result import ExactSolveResult, format_fraction
from ppe.dsl.schema import DrawSpec, VariableSpec


class ErrorDetail(BaseModel):
    loc: list[str | int] = Field(default_factory=list)
    message: str


class ErrorBody(BaseModel):
    code: str = Field(examples=["invalid_puzzle"])
    message: str
    details: list[ErrorDetail] = Field(default_factory=list)


class ErrorResponse(BaseModel):
    """Every error response has this shape."""

    error: ErrorBody


class Health(BaseModel):
    status: Literal["ok"] = "ok"
    version: str


class DistributionEntry(BaseModel):
    value: int | str
    fraction: str
    probability: float


class ExactResponse(BaseModel):
    """An exact answer. Which fields are set depends on ``kind``."""

    method: Literal["enumeration", "symmetry", "dp"]
    reason: str = Field(description="Why the planner chose this method.")
    status: Literal["ok", "undefined_condition"]
    kind: Literal["probability", "expectation", "variance", "distribution"]
    probability: float | None = Field(None, description="P(query | constraints).")
    fraction: str | None = Field(None, description="The answer as an exact fraction.")
    value: float | None = Field(None, description="E or Var, as a float.")
    distribution: list[DistributionEntry] | None = None
    p_given: str = Field(description="P(constraints) as an exact fraction.")
    counts: dict[str, int]
    weighted: bool
    given_states: list[dict[str, str]] | None = None
    hit_states: list[dict[str, str]] | None = None
    notes: list[str] = Field(default_factory=list)

    @classmethod
    def from_result(cls, r: ExactSolveResult) -> ExactResponse:
        dist = None
        if r.distribution is not None:
            dist = [
                DistributionEntry(value=v, fraction=format_fraction(p) or "0", probability=float(p))
                for v, p in r.distribution
            ]
        return cls(
            method=r.method,  # type: ignore[arg-type]
            reason=r.reason,
            status=r.status,
            kind=r.kind,
            probability=r.probability,
            fraction=format_fraction(r.fraction),
            value=float(r.value) if r.value is not None else None,
            distribution=dist,
            p_given=format_fraction(r.mass_given) or "0",
            counts=r.counts,
            weighted=r.weighted,
            given_states=r.given_states,
            hit_states=r.hit_states,
            notes=list(r.notes),
        )


class MonteCarloResponse(BaseModel):
    method: Literal["monte_carlo"] = "monte_carlo"
    reason: str
    status: Literal["ok", "no_accepted_samples"]
    kind: Literal["probability", "expectation"]
    probability: float | None = None
    value: float | None = None
    confidence_interval: tuple[float, float] | None
    confidence_level: float
    counts: dict[str, int]
    effective_sample_size: float
    acceptance_rate: float
    sampler: Literal["rejection", "likelihood_weighting"]
    engine: Literal["python", "numpy"] = "python"
    stopped_early: bool
    warnings: list[str]
    elapsed_seconds: float

    @classmethod
    def from_result(cls, r: MonteCarloResult) -> MonteCarloResponse:
        return cls(
            reason=r.reason,
            status=r.status,  # type: ignore[arg-type]
            kind=r.kind,
            probability=r.probability,
            value=r.value,
            confidence_interval=r.confidence_interval,
            confidence_level=r.confidence_level,
            counts=r.counts,
            effective_sample_size=r.effective_sample_size,
            acceptance_rate=r.acceptance_rate,
            sampler=r.sampler,
            engine=r.engine,
            stopped_early=r.stopped_early,
            warnings=list(r.warnings),
            elapsed_seconds=r.elapsed_seconds,
        )


class StepModel(BaseModel):
    kind: str
    title: str
    text: str
    latex: str = ""
    data: dict[str, Any] = Field(default_factory=dict)


class ExplainResponse(ExactResponse):
    explanation: str = Field(description="Plain-text explanation.")
    markdown: str
    steps: list[StepModel]
    question: str = Field(description="The puzzle as an English question.")
    text: str = Field(description="The query in text syntax.")

    @classmethod
    def build(
        cls, r: ExactSolveResult, ex: Explanation, question: str, text: str
    ) -> ExplainResponse:
        base = ExactResponse.from_result(r).model_dump()
        return cls(
            **base,
            explanation=ex.to_text(),
            markdown=ex.to_markdown(),
            steps=[StepModel(**s.__dict__) for s in ex.steps],
            question=question,
            text=text,
        )


class ParseRequest(BaseModel):
    """Variables (and draws) plus a query in text syntax."""

    variables: list[VariableSpec] = Field(default_factory=list)
    draws: list[DrawSpec] = Field(default_factory=list)
    text: str = Field(min_length=1, max_length=4000, examples=["P(d1 + d2 == 7 | d1 != d2)"])


class TextResponse(BaseModel):
    text: str
    question: str
