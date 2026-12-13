"""Deterministic natural-language rendering of puzzles.

:func:`render_question` turns a spec into an interview-style question, for example
"Two fair coins are flipped. Given that at least one shows heads, what is the
probability that both show heads?". Templates cover coins, dice, draws, dependent
variables and every event type; anything without a template falls back to the text
syntax, so the output is always correct even when it is not elegant.
"""

from __future__ import annotations

from collections.abc import Sequence
from fractions import Fraction

from ppe.core.result import format_fraction
from ppe.dsl.schema import (
    AllDistinct,
    AndEvent,
    Compare,
    CountConstraint,
    DistributionQuery,
    EventNode,
    ExpectationQuery,
    ExprNode,
    Increasing,
    InSet,
    MaxCompare,
    MinCompare,
    Multiplicities,
    NotEvent,
    OrEvent,
    PuzzleSpec,
    Run,
    SumConstraint,
    ValueConstraint,
    VarCompare,
    VariableSpec,
    VarianceQuery,
    is_int_literal,
)
from ppe.dsl.text import Printer, format_vars

NUMBERS = [
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "eleven", "twelve",
]  # fmt: skip

POKER = {
    (2, 1, 1, 1): "exactly one pair",
    (2, 2, 1): "two pair",
    (3, 1, 1): "three of a kind (and no pair)",
    (3, 2): "a full house",
    (4, 1): "four of a kind",
    (5,): "all the same",
    (1, 1, 1, 1, 1): "all different",
}

OP_WORDS = {
    "==": "exactly",
    "!=": "not exactly",
    ">=": "at least",
    "<=": "at most",
    ">": "more than",
    "<": "fewer than",
}
CMP_WORDS = {
    "==": "is",
    "!=": "is not",
    ">=": "is at least",
    "<=": "is at most",
    ">": "is greater than",
    "<": "is less than",
}


def num(n: int) -> str:
    return NUMBERS[n] if 0 <= n < len(NUMBERS) else str(n)


def _plural(n: int, word: str) -> str:
    return f"{num(n)} {word}" + ("" if n == 1 else "s")


class _Ctx:
    def __init__(self, spec: PuzzleSpec) -> None:
        self.spec = spec
        self.domains = dict(spec.all_variables())
        self.coins = {n for n, d in self.domains.items() if sorted(d) == ["H", "T"]}
        self.numeric = {n for n, d in self.domains.items() if all(is_int_literal(x) for x in d)}
        self.draw_names = {n for d in spec.draws for n in d.var_names}
        self.printer = Printer(self.domains)

    def value(self, var: str, raw: str) -> str:
        if var in self.coins:
            return {"H": "heads", "T": "tails"}[raw]
        return raw

    def group_noun(self, names: Sequence[str]) -> str:
        """'the coins', 'the dice', or the variable list."""
        everything = [n for n in self.domains if n not in self.draw_names]
        if list(names) == everything and len(names) > 1:
            if all(n in self.coins for n in names):
                return "the coins"
            if all(n in self.numeric for n in names):
                return "the dice" if self._dice_like(names) else "the numbers"
        for d in self.spec.draws:
            if list(names) == d.var_names:
                return "the drawn items"
        return format_vars(list(names))

    def _dice_like(self, names: Sequence[str]) -> bool:
        return all(
            self.domains[n] == [str(i) for i in range(1, len(self.domains[n]) + 1)] for n in names
        )


def _describe_setup(ctx: _Ctx) -> str:
    spec = ctx.spec
    parts: list[str] = []
    independent = [v for v in spec.variables if not v.parents]
    groups: list[list[VariableSpec]] = []
    for v in independent:
        if groups and _same_kind(groups[-1][0], v):
            groups[-1].append(v)
        else:
            groups.append([v])
    for g in groups:
        parts.append(_describe_group(ctx, g))
    for v in spec.variables:
        if v.parents:
            parts.append(_describe_dependent(v))
    for d in spec.draws:
        pop = ", ".join(f"{c} {k}" for k, c in d.population.items() if c)
        total = sum(d.population.values())
        what = "items are" if d.n > 1 else "item is"
        order = (
            f" and recorded in order as {format_vars(d.var_names)}"
            if d.ordered
            else f" ({format_vars(d.var_names)})"
        )
        parts.append(
            f"{num(d.n).capitalize()} {what} drawn without replacement from {total} ({pop}){order}."
        )
    return " ".join(parts)


def _same_kind(a: VariableSpec, b: VariableSpec) -> bool:
    return a.domain == b.domain and a.probabilities() == b.probabilities()


def _describe_group(ctx: _Ctx, g: list[VariableSpec]) -> str:
    v = g[0]
    n = len(g)
    names = format_vars([x.name for x in g])
    ps = v.probabilities()
    uniform = not v.is_weighted
    if v.name in ctx.coins:
        if uniform:
            noun = "A fair coin is" if n == 1 else f"{num(n).capitalize()} fair coins are"
        else:
            p = ps[v.domain.index("H")]
            each = "lands" if n == 1 else "each landing"
            noun = (
                f"A coin that lands heads with probability {format_fraction(p)} is"
                if n == 1
                else f"{num(n).capitalize()} coins, {each} heads with probability "
                f"{format_fraction(p)}, are"
            )
        return f"{noun} flipped ({names})."
    if ctx._dice_like([x.name for x in g]):
        sides = len(v.domain)
        if uniform:
            noun = (
                f"A fair {sides}-sided die is"
                if n == 1
                else f"{num(n).capitalize()} fair {sides}-sided dice are"
            )
            return f"{noun} rolled ({names})."
        weights = ", ".join(f"{x}: {format_fraction(p)}" for x, p in zip(v.domain, ps, strict=True))
        noun = "A loaded die is" if n == 1 else f"{num(n).capitalize()} loaded dice are"
        return f"{noun} rolled ({names}), each face with probability {weights}."
    dom = ", ".join(v.domain)
    if uniform:
        noun = "Variable" if n == 1 else "Variables"
        return f"{noun} {names} {'is' if n == 1 else 'are each'} chosen uniformly from {{{dom}}}."
    weights = ", ".join(f"{x}: {format_fraction(p)}" for x, p in zip(v.domain, ps, strict=True))
    verb = "takes" if n == 1 else "each take"
    noun = "Variable" if n == 1 else "Variables"
    return f"{noun} {names} {verb} a value in {{{dom}}} with probabilities {weights}."


def _describe_dependent(v: VariableSpec) -> str:
    assert v.parents
    assert v.cpt is not None
    table = v.conditional_probabilities()
    rows = []
    for key, ps in table.items():
        dist = ", ".join(
            f"{x} with probability {format_fraction(p)}"
            for x, p in zip(v.domain, ps, strict=True)
            if p
        )
        cond = " and ".join(f"{p} is {k}" for p, k in zip(v.parents, key, strict=True))
        if sum(1 for p in ps if p) == 1:
            dist = next(x for x, p in zip(v.domain, ps, strict=True) if p)
            dist = f"always {dist}"
        rows.append(f"if {cond}, {v.name} is {dist}")
    return f"Then {v.name} depends on {', '.join(v.parents)}: " + "; ".join(rows) + "."


def event_phrase(ctx: _Ctx, e: EventNode) -> str:
    p = ctx.printer
    if isinstance(e, CountConstraint):
        names = e.vars
        coin = all(n in ctx.coins or ctx._dice_like([n]) for n in names)
        vals = " or ".join(ctx.value(names[0], v) for v in e.values)
        n_all = len(names)
        noun = ctx.group_noun(names)

        def verb(singular: bool) -> str:
            if coin:
                return "shows" if singular else "show"
            return "is" if singular else "are"

        if e.op == "==" and e.k == n_all and n_all > 1:
            if noun.startswith("the "):
                core = noun[4:]
                who = f"both {core}" if n_all == 2 else f"all {num(n_all)} {core}"
            else:
                who = f"all of {noun}"
            return f"{who} {verb(False)} {vals}"
        if e.op == "==" and e.k == 0:
            return f"none of {noun} {verb(True)} {vals}"
        singular = e.k == 1 and e.op in ("==", ">=", "<=")
        return f"{OP_WORDS[e.op]} {num(e.k)} of {noun} {verb(singular)} {vals}"
    if isinstance(e, ValueConstraint):
        if e.var in ctx.coins:
            return f"{e.var} shows {ctx.value(e.var, e.value)}"
        return f"{e.var} is {e.value}"
    if isinstance(e, InSet):
        return f"{e.var} is one of {', '.join(e.values)}"
    if isinstance(e, SumConstraint):
        what = "the sum" if len(e.vars) > 1 else e.vars[0]
        if len(e.vars) > 1:
            what = f"the sum of {ctx.group_noun(e.vars)}"
        return f"{what} {CMP_WORDS[e.op]} {e.k}"
    if isinstance(e, MaxCompare):
        return f"the highest of {ctx.group_noun(e.vars)} {CMP_WORDS[e.op]} {e.k}"
    if isinstance(e, MinCompare):
        return f"the lowest of {ctx.group_noun(e.vars)} {CMP_WORDS[e.op]} {e.k}"
    if isinstance(e, VarCompare):
        return (
            f"{e.left} {CMP_WORDS[e.op]} {e.right}"
            if e.op != "=="
            else f"{e.left} equals {e.right}"
        )
    if isinstance(e, AllDistinct):
        return f"{ctx.group_noun(e.vars)} are all different"
    if isinstance(e, Increasing):
        sym = " < " if e.strict else " ≤ "
        return sym.join(e.vars)
    if isinstance(e, Run):
        if e.values and len(e.values) == 1:
            v = ctx.value(e.vars[0], e.values[0])
            return f"there are at least {num(e.length)} {v} in a row"
        return f"at least {num(e.length)} consecutive values in {format_vars(e.vars)} are equal"
    if isinstance(e, Multiplicities):
        pat = tuple(sorted(e.pattern, reverse=True))
        if len(e.vars) == 5 and pat in POKER:
            return f"the hand is {POKER[pat]}"
        return (
            f"the values of {format_vars(e.vars)} repeat in the pattern {'+'.join(map(str, pat))}"
        )
    if isinstance(e, AndEvent):
        if not e.args:
            return "anything happens"
        return " and ".join(event_phrase(ctx, a) for a in e.args)
    if isinstance(e, OrEvent):
        if not e.args:
            return "nothing happens"
        return " or ".join(event_phrase(ctx, a) for a in e.args)
    if isinstance(e, NotEvent):
        return f"it is not the case that {event_phrase(ctx, e.arg)}"
    if isinstance(e, Compare):
        return (
            p.event(e).replace("==", "=").replace("!=", "≠").replace(">=", "≥").replace("<=", "≤")
        )
    raise TypeError(type(e).__name__)  # pragma: no cover


def expr_phrase(ctx: _Ctx, x: ExprNode) -> str:
    return ctx.printer.expr(x)


def render_question(spec: PuzzleSpec) -> str:
    """The puzzle as one English paragraph ending in a question."""
    ctx = _Ctx(spec)
    setup = _describe_setup(ctx)
    cond = ""
    if spec.constraints:
        cond = "Given that " + " and ".join(event_phrase(ctx, c) for c in spec.constraints) + ", "
    q = spec.query
    if isinstance(q, ExpectationQuery):
        ask = f"what is the expected value of {expr_phrase(ctx, q.expr)}?"
    elif isinstance(q, VarianceQuery):
        ask = f"what is the variance of {expr_phrase(ctx, q.expr)}?"
    elif isinstance(q, DistributionQuery):
        ask = f"what is the distribution of {expr_phrase(ctx, q.expr)}?"
    else:
        ask = f"what is the probability that {event_phrase(ctx, q)}?"
    sentence = cond + ask
    return f"{setup} {sentence[0].upper()}{sentence[1:]}"


def describe_answer(f: Fraction | None) -> str:
    return format_fraction(f) or "undefined"
