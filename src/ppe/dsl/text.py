"""Text syntax for queries, and a printer from the JSON DSL back to text.

Grammar (whitespace is ignored)::

    query      := "P" "(" event ["|" cond] ")"
                | ("E" | "Var" | "Dist" | "PMF") "[" expr ["|" cond] "]"
    cond       := event ("," event)*
    event      := and ("or" and)*                    -- also "||"
    and        := not ("and" not)*                   -- also "&&", "&"
    not        := ("not" | "!") not | primary
    primary    := "(" event ")" | "true" | "false"
                | "all_distinct" "(" vars ")"
                | ("increasing" | "nondecreasing") "(" vars ")"
                | "run" "(" INT "," vars [("==" lit | "in" set)] ")"
                | "multiplicities" "(" vars ")" "==" "[" INT ("," INT)* "]"
                | expr OP expr | expr "in" set
    expr       := term (("+" | "-") term)*
    term       := unary ("*" unary)*
    unary      := "-" unary | atom
    atom       := INT | STRING | NAME | "(" expr ")"
                | ("max" | "min") "(" expr ("," expr)* ")"
                | "sum" "(" vars ")" | "abs" "(" expr ")"
                | "count" "(" vars ("==" lit | "in" set) ")"
                | "I" "(" event ")"
    vars       := NAME (".." NAME)? ("," NAME (".." NAME)?)*      -- d1..d5 is a range
    set        := "{" lit ("," lit)* "}"
    OP         := "==" | "=" | "!=" | ">=" | "<=" | ">" | "<"

A bare name that is not a variable is a symbol (``c1 == H``); quote values that
clash with a variable name or contain spaces (``ball == 'dark red'``).

Comparisons compile to the most specific DSL node (``value_eq``, ``in_set``,
``sum_eq``, ``count_eq``, ``max_cmp``, ``min_cmp``, ``var_cmp``), which keeps them
readable and lets the DP solver handle them; anything else becomes ``compare``.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from ppe.dsl.schema import (
    AbsExpr,
    AddExpr,
    AllDistinct,
    AndEvent,
    Compare,
    ConstExpr,
    CountConstraint,
    CountExpr,
    DistributionQuery,
    EventNode,
    ExpectationQuery,
    ExprNode,
    Increasing,
    IndicatorExpr,
    InSet,
    MaxCompare,
    MaxExpr,
    MinCompare,
    MinExpr,
    MulExpr,
    Multiplicities,
    NotEvent,
    OrEvent,
    PuzzleSpec,
    Run,
    SubExpr,
    SumConstraint,
    SumExpr,
    ValueConstraint,
    VarCompare,
    VarExpr,
    VarianceQuery,
)


class ParseError(ValueError):
    """Bad query text. ``pos`` is the character offset of the problem."""

    def __init__(self, message: str, text: str, pos: int) -> None:
        caret = " " * pos + "^"
        super().__init__(f"{message} at position {pos}\n  {text}\n  {caret}")
        self.pos = pos


_TOKEN = re.compile(
    r"""\s*(?:
        (?P<num>\d+)
      | (?P<str>'[^']*'|"[^"]*")
      | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
      | (?P<op>\.\.|==|!=|>=|<=|&&|\|\||[=<>!&|+\-*(),\[\]{}])
    )""",
    re.VERBOSE,
)

_OPS = {"==", "=", "!=", ">=", "<=", ">", "<"}


@dataclass(frozen=True)
class Tok:
    kind: str  # num | str | name | op | end
    text: str
    pos: int


def tokenize(text: str) -> list[Tok]:
    out: list[Tok] = []
    pos = 0
    while pos < len(text):
        if text[pos:].strip() == "":
            break
        m = _TOKEN.match(text, pos)
        if not m or m.end() == pos:
            bad = pos + len(text[pos:]) - len(text[pos:].lstrip())
            raise ParseError(f"unexpected character {text[bad]!r}", text, bad)
        kind = m.lastgroup
        assert kind is not None
        start = m.start(kind)
        tok_text = m.group(kind)
        if kind == "str":
            tok_text = tok_text[1:-1]
        out.append(Tok(kind, tok_text, start))
        pos = m.end()
    out.append(Tok("end", "", len(text)))
    return out


# Intermediate expression forms produced by the parser before node selection.
@dataclass(frozen=True)
class _Name:
    name: str


@dataclass(frozen=True)
class _Lit:
    value: int | str


class _Parser:
    def __init__(
        self, text: str, var_names: Iterable[str], domains: dict[str, list[str]] | None = None
    ) -> None:
        self.text = text
        self.toks = tokenize(text)
        self.i = 0
        self.names = set(var_names)
        self.domains = domains or {}

    # token helpers ------------------------------------------------------------

    @property
    def tok(self) -> Tok:
        return self.toks[self.i]

    def error(self, msg: str, tok: Tok | None = None) -> ParseError:
        t = tok or self.tok
        return ParseError(msg, self.text, t.pos)

    def accept(self, *texts: str) -> Tok | None:
        t = self.tok
        if t.kind in ("op", "name") and t.text in texts:
            self.i += 1
            return t
        return None

    def expect(self, *texts: str) -> Tok:
        t = self.accept(*texts)
        if t is None:
            want = " or ".join(repr(x) for x in texts)
            got = repr(self.tok.text) if self.tok.kind != "end" else "end of input"
            raise self.error(f"expected {want}, got {got}")
        return t

    def at_end(self) -> None:
        if self.tok.kind != "end":
            raise self.error(f"unexpected {self.tok.text!r}")

    # queries ------------------------------------------------------------------

    def query(self) -> tuple[Any, list[EventNode]]:
        t = self.tok
        if t.kind == "name" and t.text == "P" and self.toks[self.i + 1].text == "(":
            self.i += 2
            q: Any = self.event()
            cond = self.condition()
            self.expect(")")
        elif t.kind == "name" and t.text in ("E", "Var", "Dist", "PMF"):
            self.i += 1
            self.expect("[")
            x = self.expr_node(self.expr())
            cond = self.condition()
            self.expect("]")
            if t.text == "E":
                q = ExpectationQuery(expr=x)
            elif t.text == "Var":
                q = VarianceQuery(expr=x)
            else:
                q = DistributionQuery(expr=x)
        else:
            raise self.error("a query starts with P(...), E[...], Var[...] or Dist[...]")
        self.at_end()
        return q, cond

    def condition(self) -> list[EventNode]:
        if not self.accept("|"):
            return []
        conds = [self.event()]
        while self.accept(","):
            conds.append(self.event())
        return conds

    # events -------------------------------------------------------------------

    def event(self) -> EventNode:
        args = [self.and_event()]
        while self.accept("or", "||"):
            args.append(self.and_event())
        return args[0] if len(args) == 1 else OrEvent(args=args)

    def and_event(self) -> EventNode:
        args = [self.not_event()]
        while self.accept("and", "&&", "&"):
            args.append(self.not_event())
        return args[0] if len(args) == 1 else AndEvent(args=args)

    def not_event(self) -> EventNode:
        if self.accept("not", "!"):
            return NotEvent(arg=self.not_event())
        return self.primary_event()

    def primary_event(self) -> EventNode:
        t = self.tok
        if t.kind == "op" and t.text == "(":
            save = self.i
            self.i += 1
            try:
                ev = self.event()
                self.expect(")")
            except ParseError:
                self.i = save
            else:
                if self.tok.text not in _OPS and self.tok.text not in ("+", "-", "*", "in"):
                    return ev
                self.i = save
            return self.comparison()
        if t.kind == "name" and self.toks[self.i + 1].text == "(":
            fn = t.text
            if fn == "all_distinct":
                self.i += 2
                vs = self.varlist()
                self.expect(")")
                return AllDistinct(vars=vs)
            if fn in ("increasing", "nondecreasing"):
                self.i += 2
                vs = self.varlist()
                self.expect(")")
                return Increasing(vars=vs, strict=fn == "increasing")
            if fn == "run":
                self.i += 2
                length = self.integer()
                self.expect(",")
                vs = self.varlist()
                values: list[str] | None = None
                if self.accept("==", "="):
                    values = [self.literal_text()]
                elif self.accept("in"):
                    values = self.literal_set()
                self.expect(")")
                return Run(vars=vs, length=length, values=values)
            if fn == "multiplicities":
                self.i += 2
                vs = self.varlist()
                self.expect(")")
                self.expect("==", "=")
                self.expect("[")
                pattern = [self.integer()]
                while self.accept(","):
                    pattern.append(self.integer())
                self.expect("]")
                return Multiplicities(vars=vs, pattern=pattern)
        if t.kind == "name" and t.text in ("true", "false") and t.text not in self.names:
            self.i += 1
            return AndEvent(args=[]) if t.text == "true" else OrEvent(args=[])
        return self.comparison()

    def comparison(self) -> EventNode:
        left = self.expr()
        start = self.tok
        if self.accept("in"):
            values = self.literal_set()
            if isinstance(left, _Name):
                return InSet(var=left.name, values=values)
            raise self.error("'in {…}' needs a variable on the left", start)
        op_tok = self.tok
        if op_tok.text not in _OPS:
            raise self.error("expected a comparison operator (==, !=, <, <=, >, >=)")
        self.i += 1
        op = "==" if op_tok.text == "=" else op_tok.text
        right = self.expr()
        return self.make_comparison(left, op, right)

    def make_comparison(self, left: Any, op: str, right: Any) -> EventNode:
        flip = {"==": "==", "!=": "!=", ">=": "<=", "<=": ">=", ">": "<", "<": ">"}
        if isinstance(left, _Lit) and not isinstance(right, _Lit):
            left, right, op = right, left, flip[op]
        if isinstance(left, _Name) and isinstance(right, _Lit) and op in ("==", "!="):
            dom = self.domains.get(left.name)
            if dom is None or str(right.value) in dom or not isinstance(right.value, int):
                node: EventNode = ValueConstraint(var=left.name, value=str(right.value))
                return node if op == "==" else NotEvent(arg=node)
        if isinstance(left, _Name) and isinstance(right, _Name):
            return VarCompare(left=left.name, op=op, right=right.name)  # type: ignore[arg-type]
        if isinstance(right, _Lit) and isinstance(right.value, int):
            k = right.value
            if isinstance(left, SumExpr):
                return SumConstraint(vars=left.vars, op=op, k=k)  # type: ignore[arg-type]
            if isinstance(left, CountExpr):
                return CountConstraint(vars=left.vars, values=left.values, op=op, k=k)  # type: ignore[arg-type]
            if isinstance(left, (MaxExpr, MinExpr)) and all(
                isinstance(a, VarExpr) for a in left.args
            ):
                names = [a.name for a in left.args if isinstance(a, VarExpr)]
                cls = MaxCompare if isinstance(left, MaxExpr) else MinCompare
                return cls(vars=names, op=op, k=k)  # type: ignore[arg-type]
        return Compare(left=self.expr_node(left), op=op, right=self.expr_node(right))  # type: ignore[arg-type]

    # expressions ----------------------------------------------------------------

    def expr(self) -> Any:
        left = self.term()
        while True:
            if self.accept("+"):
                right = self.term()
                a = self.expr_node(left)
                b = self.expr_node(right)
                # Flatten a + b + c, and turn a sum of plain variables into sum(...).
                args = (a.args if isinstance(a, AddExpr) else [a]) + [b]
                left = AddExpr(args=args)
            elif self.accept("-"):
                right = self.term()
                left = SubExpr(left=self.expr_node(left), right=self.expr_node(right))
            else:
                return self._sum_of_vars(left)

    @staticmethod
    def _sum_of_vars(x: Any) -> Any:
        if isinstance(x, AddExpr) and all(isinstance(a, VarExpr) for a in x.args):
            names = [a.name for a in x.args if isinstance(a, VarExpr)]
            if len(set(names)) == len(names):
                return SumExpr(vars=names)
        return x

    def term(self) -> Any:
        left = self.unary()
        while self.accept("*"):
            right = self.unary()
            a, b = self.expr_node(left), self.expr_node(right)
            args: list[ExprNode] = [*a.args] if isinstance(a, MulExpr) else [a]
            left = MulExpr(args=[*args, b])
        return left

    def unary(self) -> Any:
        if self.accept("-"):
            inner = self.unary()
            if isinstance(inner, _Lit) and isinstance(inner.value, int):
                return _Lit(-inner.value)
            return SubExpr(left=ConstExpr(value=0), right=self.expr_node(inner))
        return self.atom()

    def atom(self) -> Any:
        t = self.tok
        if t.kind == "num":
            self.i += 1
            return _Lit(int(t.text))
        if t.kind == "str":
            self.i += 1
            return _Lit(t.text)
        if t.kind == "op" and t.text == "(":
            self.i += 1
            x = self.expr()
            self.expect(")")
            return x
        if t.kind == "name":
            nxt = self.toks[self.i + 1].text
            if nxt == "(" and t.text not in self.names:
                return self.call(t.text)
            self.i += 1
            if t.text in self.names:
                return _Name(t.text)
            if self.domains and not any(t.text in d for d in self.domains.values()):
                raise self.error(
                    f"unknown name {t.text!r}: not a variable or a value of any variable "
                    "(quote it to use it as text)",
                    t,
                )
            return _Lit(t.text)
        raise self.error("expected a number, a name or '('")

    def call(self, fn: str) -> Any:
        t = self.tok
        self.i += 2  # name and "("
        if fn in ("max", "min"):
            args = self.call_args()
            while self.accept(","):
                args.extend(self.call_args())
            self.expect(")")
            return MaxExpr(args=args) if fn == "max" else MinExpr(args=args)
        if fn == "sum":
            vs = self.varlist()
            self.expect(")")
            return SumExpr(vars=vs)
        if fn == "abs":
            x = self.expr_node(self.expr())
            self.expect(")")
            return AbsExpr(arg=x)
        if fn == "count":
            vs = self.varlist()
            if self.accept("==", "="):
                values = [self.literal_text()]
            else:
                self.expect("in")
                values = self.literal_set()
            self.expect(")")
            return CountExpr(vars=vs, values=values)
        if fn == "I":
            ev = self.event()
            self.expect(")")
            return IndicatorExpr(event=ev)
        raise self.error(f"unknown function {fn!r}", t)

    def call_args(self) -> list[ExprNode]:
        """One argument, or a range of variables such as ``d1..d5``."""
        if self.tok.kind == "name" and self.toks[self.i + 1].text == "..":
            return [VarExpr(name=n) for n in self.var_item()]
        return [self.expr_node(self.expr())]

    def expr_node(self, x: Any) -> ExprNode:
        if isinstance(x, _Name):
            return VarExpr(name=x.name)
        if isinstance(x, _Lit):
            return ConstExpr(value=x.value)
        return x  # type: ignore[no-any-return]

    # lists ------------------------------------------------------------------------

    def integer(self) -> int:
        neg = bool(self.accept("-"))
        t = self.tok
        if t.kind != "num":
            raise self.error("expected an integer")
        self.i += 1
        return -int(t.text) if neg else int(t.text)

    def literal_text(self) -> str:
        t = self.tok
        if t.kind in ("num", "str", "name"):
            self.i += 1
            return t.text
        if t.kind == "op" and t.text == "-" and self.toks[self.i + 1].kind == "num":
            self.i += 2
            return "-" + self.toks[self.i - 1].text
        raise self.error("expected a value")

    def literal_set(self) -> list[str]:
        self.expect("{")
        values = [self.literal_text()]
        while self.accept(","):
            values.append(self.literal_text())
        self.expect("}")
        return values

    def varlist(self) -> list[str]:
        out = self.var_item()
        while self.tok.text == "," and self.toks[self.i + 1].kind == "name":
            # Stop at "," followed by something that is not a variable (e.g. in run()).
            if self.toks[self.i + 1].text not in self.names:
                break
            self.i += 1
            out.extend(self.var_item())
        return out

    def var_item(self) -> list[str]:
        t = self.tok
        if t.kind != "name":
            raise self.error("expected a variable name")
        self.i += 1
        if self.accept(".."):
            end = self.tok
            if end.kind != "name":
                raise self.error("expected a variable name after '..'")
            self.i += 1
            return expand_range(t.text, end.text, self.text, t.pos)
        return [t.text]


def expand_range(first: str, last: str, text: str = "", pos: int = 0) -> list[str]:
    """``d1..d4`` → ``[d1, d2, d3, d4]``."""
    m1 = re.fullmatch(r"(.*?)(\d+)", first)
    m2 = re.fullmatch(r"(.*?)(\d+)", last)
    if not m1 or not m2 or m1.group(1) != m2.group(1):
        raise ParseError(f"cannot expand range {first}..{last}", text, pos)
    a, b = int(m1.group(2)), int(m2.group(2))
    if b < a or b - a > 10_000:
        raise ParseError(f"bad range {first}..{last}", text, pos)
    return [f"{m1.group(1)}{i}" for i in range(a, b + 1)]


def parse_query(
    text: str, var_names: Iterable[str], domains: dict[str, list[str]] | None = None
) -> tuple[Any, list[EventNode]]:
    """Parse ``P(...)``/``E[...]`` text into ``(query node, extra constraints)``.

    With ``domains``, ``d1 == 7`` for a value outside the domain of a numeric variable
    becomes a numeric comparison (probability 0) instead of a validation error.
    """
    return _Parser(text, var_names, domains).query()


def parse_event(text: str, var_names: Iterable[str]) -> EventNode:
    p = _Parser(text, var_names)
    ev = p.event()
    p.at_end()
    return ev


def apply_query(spec: PuzzleSpec, text: str, *, keep_constraints: bool = False) -> PuzzleSpec:
    """Return a copy of ``spec`` whose query (and condition) come from ``text``."""
    domains = dict(spec.all_variables())
    query, cond = parse_query(text, list(domains), domains)
    data = spec.model_dump(mode="json", exclude_none=True)
    base = data["constraints"] if keep_constraints else []
    data["constraints"] = base + [c.model_dump(mode="json", exclude_none=True) for c in cond]
    data["query"] = query.model_dump(mode="json", exclude_none=True)
    return PuzzleSpec.model_validate(data)


# ── Printer ─────────────────────────────────────────────────────────────────────

_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
_INT = re.compile(r"-?\d+\Z")
_KEYWORDS = {"and", "or", "not", "in", "true", "false"}


def _lit(value: str, names: set[str]) -> str:
    if _INT.match(value):
        return value
    if _IDENT.match(value) and value not in names and value not in _KEYWORDS:
        return value
    q = '"' if "'" in value else "'"
    return f"{q}{value}{q}"


def format_vars(names: Sequence[str]) -> str:
    """``[d1, d2, d3, d4]`` → ``d1..d4``; other lists are comma-separated."""
    out: list[str] = []
    i = 0
    while i < len(names):
        m = re.fullmatch(r"(.*?)(\d+)", names[i])
        j = i
        if m:
            prefix, start = m.group(1), int(m.group(2))
            while (
                j + 1 < len(names)
                and names[j + 1] == f"{prefix}{start + (j + 1 - i)}"
                and not m.group(2).startswith("0")
            ):
                j += 1
        if j - i >= 2:
            out.append(f"{names[i]}..{names[j]}")
        else:
            out.extend(names[i : j + 1])
        i = j + 1
    return ", ".join(out)


class Printer:
    """Render DSL nodes as text in the syntax :func:`parse_query` reads."""

    def __init__(self, var_names: Iterable[str] = ()) -> None:
        self.names = set(var_names)

    def lit(self, v: str) -> str:
        return _lit(v, self.names)

    def values(self, vs: Sequence[str]) -> str:
        if len(vs) == 1:
            return f"== {self.lit(vs[0])}"
        return "in {" + ", ".join(self.lit(v) for v in vs) + "}"

    def event(self, e: EventNode, parent: str = "") -> str:
        if isinstance(e, CountConstraint):
            return f"count({format_vars(e.vars)} {self.values(e.values)}) {e.op} {e.k}"
        if isinstance(e, ValueConstraint):
            return f"{e.var} == {self.lit(e.value)}"
        if isinstance(e, SumConstraint):
            if 2 <= len(e.vars) <= 3:
                return f"{' + '.join(e.vars)} {e.op} {e.k}"
            return f"sum({format_vars(e.vars)}) {e.op} {e.k}"
        if isinstance(e, MaxCompare):
            return f"max({format_vars(e.vars)}) {e.op} {e.k}"
        if isinstance(e, MinCompare):
            return f"min({format_vars(e.vars)}) {e.op} {e.k}"
        if isinstance(e, VarCompare):
            return f"{e.left} {e.op} {e.right}"
        if isinstance(e, InSet):
            return f"{e.var} in {{{', '.join(self.lit(v) for v in e.values)}}}"
        if isinstance(e, AllDistinct):
            return f"all_distinct({format_vars(e.vars)})"
        if isinstance(e, Increasing):
            fn = "increasing" if e.strict else "nondecreasing"
            return f"{fn}({format_vars(e.vars)})"
        if isinstance(e, Run):
            tail = f" {self.values(e.values)}" if e.values else ""
            return f"run({e.length}, {format_vars(e.vars)}{tail})"
        if isinstance(e, Multiplicities):
            return f"multiplicities({format_vars(e.vars)}) == [{', '.join(map(str, e.pattern))}]"
        if isinstance(e, Compare):
            return f"{self.expr(e.left)} {e.op} {self.expr(e.right)}"
        if isinstance(e, AndEvent):
            if not e.args:
                return "true"
            s = " and ".join(self.event(a, "and") for a in e.args)
            return f"({s})" if parent in ("not",) else s
        if isinstance(e, OrEvent):
            if not e.args:
                return "false"
            s = " or ".join(self.event(a, "or") for a in e.args)
            return f"({s})" if parent in ("and", "not") else s
        if isinstance(e, NotEvent):
            inner = self.event(e.arg, "not")
            if isinstance(e.arg, (AndEvent, OrEvent)) and e.arg.args:
                return f"not {inner}"
            return f"not ({inner})"
        raise TypeError(type(e).__name__)  # pragma: no cover

    def expr(self, x: ExprNode, parent: str = "") -> str:
        if isinstance(x, ConstExpr):
            if isinstance(x.value, int):
                return f"({x.value})" if x.value < 0 and parent else str(x.value)
            return self.lit(x.value)
        if isinstance(x, VarExpr):
            return x.name
        if isinstance(x, SumExpr):
            if 2 <= len(x.vars) <= 3:
                s = " + ".join(x.vars)
                return f"({s})" if parent in ("mul", "sub_r", "sub_l") else s
            return f"sum({format_vars(x.vars)})"
        if isinstance(x, CountExpr):
            return f"count({format_vars(x.vars)} {self.values(x.values)})"
        if isinstance(x, (MaxExpr, MinExpr)):
            fn = "max" if isinstance(x, MaxExpr) else "min"
            return f"{fn}({', '.join(self.expr(a) for a in x.args)})"
        if isinstance(x, AddExpr):
            s = " + ".join(self.expr(a, "add") for a in x.args)
            return f"({s})" if parent in ("mul", "sub_r") else s
        if isinstance(x, SubExpr):
            s = f"{self.expr(x.left, 'sub_l')} - {self.expr(x.right, 'sub_r')}"
            return f"({s})" if parent in ("mul", "sub_r") else s
        if isinstance(x, MulExpr):
            return " * ".join(self.expr(a, "mul") for a in x.args)
        if isinstance(x, AbsExpr):
            return f"abs({self.expr(x.arg)})"
        if isinstance(x, IndicatorExpr):
            return f"I({self.event(x.event)})"
        raise TypeError(type(x).__name__)  # pragma: no cover

    def query(self, spec: PuzzleSpec) -> str:
        cond = ", ".join(self.event(c) for c in spec.constraints)
        bar = f" | {cond}" if cond else ""
        q = spec.query
        if isinstance(q, ExpectationQuery):
            return f"E[{self.expr(q.expr)}{bar}]"
        if isinstance(q, VarianceQuery):
            return f"Var[{self.expr(q.expr)}{bar}]"
        if isinstance(q, DistributionQuery):
            return f"Dist[{self.expr(q.expr)}{bar}]"
        return f"P({self.event(q)}{bar})"


def to_text(spec: PuzzleSpec) -> str:
    """The puzzle's query and condition in text syntax, e.g. ``P(c1 == H | ...)``."""
    return Printer(n for n, _ in spec.all_variables()).query(spec)


def event_text(e: EventNode, spec: PuzzleSpec | None = None) -> str:
    names = [n for n, _ in spec.all_variables()] if spec else []
    return Printer(names).event(e)
