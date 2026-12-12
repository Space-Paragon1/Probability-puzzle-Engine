"""Step-by-step explanations of exact solves.

:func:`build_explanation` returns an :class:`Explanation`: a list of structured
:class:`Step` objects (variables, sample space, condition, query, Bayes' rule, result,
and, when relevant, the DP recurrence and the common wrong answer). Each step carries
plain text and a LaTeX formula; :meth:`Explanation.to_text` and
:meth:`Explanation.to_markdown` render the whole thing. :func:`explain` keeps the
original plain-text interface.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from fractions import Fraction
from typing import Any

from ppe.core.result import ExactSolveResult, format_count, format_fraction
from ppe.dsl.schema import (
    CountConstraint,
    EventNode,
    PuzzleSpec,
    SumConstraint,
    ValueConstraint,
    VariableSpec,
)
from ppe.dsl.text import Printer, format_vars

#: Explanations name the naive answer when it is at least this far from the truth.
TRAP_THRESHOLD = Fraction(1, 20)


@dataclass
class Step:
    kind: str
    title: str
    text: str
    latex: str = ""
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class Explanation:
    steps: list[Step]
    answer: str | None
    answer_float: float | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "steps": [asdict(s) for s in self.steps],
            "answer": self.answer,
            "answer_float": self.answer_float,
        }

    def to_text(self) -> str:
        blocks = []
        for s in self.steps:
            body = "\n".join(f"  {line}" if line else "" for line in s.text.splitlines())
            blocks.append(f"{s.title}:\n{body}" if s.kind != "result" else s.text)
        return "\n\n".join(blocks)

    def to_markdown(self) -> str:
        out = []
        for i, s in enumerate(self.steps, 1):
            out.append(f"**{i}. {s.title}.** {s.text}")
            if s.latex:
                out.append(f"$$\n{s.latex}\n$$")
        return "\n\n".join(out)


def _as_fraction(hit: int, given: int) -> str:
    """``hit/given`` in lowest terms (kept for backwards compatibility)."""
    if given == 0:
        return "undefined (no states satisfy the constraints)"
    return format_fraction(Fraction(hit, given)) or "0"


def _describe_constraint(c: EventNode) -> str:
    """One event in text syntax (kept for backwards compatibility)."""
    if isinstance(c, CountConstraint):
        return f"count of {{{', '.join(c.values)}}} among [{', '.join(c.vars)}] {c.op} {c.k}"
    if isinstance(c, ValueConstraint):
        return f"{c.var} == {c.value}"
    if isinstance(c, SumConstraint):
        return f"sum({' + '.join(c.vars)}) {c.op} {c.k}"
    return Printer().event(c)


def _latex_frac(f: Fraction) -> str:
    if f.denominator == 1:
        return str(f.numerator)
    sign = "-" if f < 0 else ""
    return f"{sign}\\frac{{{abs(f.numerator)}}}{{{f.denominator}}}"


def _describe_var(v: VariableSpec) -> str:
    dom = ", ".join(v.domain)
    if v.parents:
        assert v.cpt is not None
        rows = "; ".join(
            f"if {','.join(v.parents)} = {k}: "
            + ", ".join(
                f"{d}:{format_fraction(p)}"
                for d, p in zip(
                    v.domain, v.conditional_probabilities()[tuple(k.split(","))], strict=True
                )
            )
            for k in v.cpt
        )
        return f"{v.name} ∈ {{{dom}}} depends on {', '.join(v.parents)} ({rows})"
    if v.weights is not None and v.is_weighted:
        ps = ", ".join(f"{format_fraction(p)}" for p in v.probabilities())
        return f"{v.name} ∈ {{{dom}}}  [weights: {ps}]"
    return f"{v.name} ∈ {{{dom}}}"


def build_explanation(
    puzzle: PuzzleSpec,
    result: ExactSolveResult,
    naive: ExactSolveResult | None = None,
) -> Explanation:
    """Explain ``result``. Pass ``naive`` (the same query without constraints) to get
    the common-wrong-answer step; :func:`ppe.api_helpers.solve_and_explain` does this."""
    printer = Printer(n for n, _ in puzzle.all_variables())
    steps: list[Step] = []

    # 1. Variables
    lines = [_describe_var(v) for v in puzzle.variables]
    for d in puzzle.draws:
        pop = ", ".join(f"{k}×{c}" for k, c in d.population.items())
        order = "ordered" if d.ordered else "unordered"
        lines.append(
            f"{format_vars(d.var_names)}: {d.n} draws without replacement from "
            f"{sum(d.population.values())} items ({pop}), {order}"
        )
    steps.append(Step("variables", "Variables", "\n".join(lines)))

    # 2. Sample space
    counts = result.counts
    space = f"{format_count(counts['total'])} states with positive probability"
    if not result.weighted:
        space += ", all equally likely"
    method_note = {
        "enumeration": "Every state is enumerated.",
        "symmetry": "Exchangeable variables are grouped by how many take each value, "
        "and each group is weighted by its multinomial probability.",
        "dp": "The solver folds the variables in one at a time, keeping the probability "
        "of each value of the statistics the events depend on.",
    }.get(result.method, "")
    steps.append(
        Step(
            "sample_space",
            "Sample space",
            f"{space}. {method_note}".strip(),
            data={"total": counts["total"], "method": result.method, "reason": result.reason},
        )
    )
    if result.method == "dp":
        steps.append(
            Step(
                "recurrence",
                "Recurrence",
                "With f_i(s) the probability that the first i variables give statistic "
                "value s: f_i(s) = Σ_x P(X_i = x) · f_{i-1}(s − x), starting from "
                "f_0(0) = 1. For sums this is the product of generating functions "
                "∏ (Σ_x P(X_i = x) z^x).",
                latex=r"f_i(s) = \sum_x P(X_i = x)\, f_{i-1}(s - x),\qquad f_0(0) = 1",
            )
        )

    # 3. Condition
    if puzzle.constraints:
        cond = "\n".join(printer.event(c) for c in puzzle.constraints)
        g = result.mass_given
        given, total = format_count(counts["given"]), format_count(counts["total"])
        text = f"{cond}\n{given} of {total} states satisfy it"
        text += f"; P(condition) = {format_fraction(g)}."
        steps.append(
            Step(
                "condition",
                "Constraints (given)",
                text,
                latex=f"P(G) = {_latex_frac(g)}",
                data={"given": counts["given"], "p_given": format_fraction(g)},
            )
        )
    else:
        steps.append(Step("condition", "Constraints (given)", "none (unconditional)"))

    # 4. Query
    kind = result.kind
    if kind == "probability":
        qtext = printer.event(puzzle.query)  # type: ignore[arg-type]
    else:
        qtext = f"{kind} of {printer.expr(puzzle.query.expr)}"  # type: ignore[union-attr]
    steps.append(Step("query", "Query", qtext))

    # 5. Result
    if result.status != "ok":
        steps.append(
            Step(
                "result",
                "Result",
                "No state satisfies the constraints, so P(condition) = 0 and the "
                "conditional answer is undefined.",
            )
        )
        return Explanation(steps, None, None)

    if kind == "probability":
        assert result.fraction is not None
        assert result.mass_hit is not None
        g, h = result.mass_given, result.mass_hit
        ans = result.fraction
        if puzzle.constraints:
            text = (
                f"{format_count(counts['hit'])} of the {format_count(counts['given'])} states "
                "that satisfy the "
                "condition also satisfy the query."
            )
            if result.weighted:
                text += (
                    f" Weighing states by probability, P(Q and G) = {format_fraction(h)} "
                    f"and P(G) = {format_fraction(g)}."
                )
            steps.append(
                Step(
                    "bayes",
                    "Conditioning",
                    text + " By the definition of conditional probability, "
                    "P(Q | G) = P(Q and G) / P(G).",
                    latex=(
                        r"P(Q \mid G) = \frac{P(Q \cap G)}{P(G)} = "
                        f"\\frac{{{_latex_frac(h)}}}{{{_latex_frac(g)}}} = {_latex_frac(ans)}"
                    ),
                )
            )
        state_lines = [
            "State counts:",
            f"  Total states      : {counts['total']:>6}",
            f"  Satisfying given  : {counts['given']:>6}",
            f"  Satisfying query  : {counts['hit']:>6}",
        ]
        label = "P(query | given)" if puzzle.constraints else "P(query)"
        tag = "  [weighted]" if result.weighted else ""
        steps.append(
            Step(
                "result",
                "Result",
                "\n".join(state_lines) + f"\n\n{label} = {format_fraction(ans)} ≈ "
                f"{float(ans):.4f}{tag}",
                latex=f"{_latex_frac(ans)} \\approx {float(ans):.4f}",
                data={"fraction": format_fraction(ans), "float": float(ans)},
            )
        )
    elif kind in ("expectation", "variance"):
        assert result.value is not None
        sym = "E" if kind == "expectation" else "Var"
        expr = printer.expr(puzzle.query.expr)  # type: ignore[union-attr]
        how = "E[X] = Σ x · P(X = x | G)" if kind == "expectation" else "Var[X] = E[X²] − E[X]²"
        steps.append(
            Step(
                "result",
                "Result",
                f"{how}\n\n{sym}[{expr}] = {format_fraction(result.value)} ≈ "
                f"{float(result.value):.4f}",
                latex=f"\\mathrm{{{sym}}}[X] = {_latex_frac(result.value)}",
                data={"fraction": format_fraction(result.value), "float": float(result.value)},
            )
        )
    else:
        assert result.distribution is not None
        rows = "\n".join(f"P(X = {v}) = {format_fraction(p)}" for v, p in result.distribution)
        steps.append(Step("result", "Result", rows))

    # 6. Common wrong answer
    if (
        naive is not None
        and kind == "probability"
        and naive.fraction is not None
        and result.fraction is not None
        and puzzle.constraints
    ):
        gap = abs(naive.fraction - result.fraction)
        if gap >= TRAP_THRESHOLD:
            steps.append(
                Step(
                    "trap",
                    "Common wrong answer",
                    f"Ignoring the condition gives P(query) = {format_fraction(naive.fraction)}"
                    f" ≈ {float(naive.fraction):.4f}. That is the answer to a different "
                    "question: the condition removes states and changes the weight of the "
                    f"rest, which moves the answer to {format_fraction(result.fraction)}.",
                    data={
                        "naive": format_fraction(naive.fraction),
                        "gap": float(gap),
                    },
                )
            )
    return Explanation(
        steps,
        format_fraction(result.fraction),
        float(result.fraction) if result.fraction is not None else None,
    )


def explain(puzzle: PuzzleSpec, result: ExactSolveResult) -> str:
    """Plain-text explanation of ``result``."""
    return build_explanation(puzzle, result).to_text()
