"""Bounded continuous distributions, solved by discretisation.

Each variable's range is cut into ``n`` equal bins. A bin gets its exact probability
mass (from the distribution's CDF) and stands at its midpoint. The query is evaluated
over the product grid, then the grid is doubled and the two answers are combined by
Richardson extrapolation, which removes the leading error term. The difference
between the extrapolated and the fine-grid answer is reported as an error estimate.

Queries use a small, safe expression language (it is parsed, never ``eval``-ed)::

    P(x + y < 1)
    P(max(x, y) > 0.5 | x < 0.8)
    E(x * y)
    E(abs(x - y) | x + y < 1)

Supported: numbers, variable names, ``+ - * / **``, comparisons (chains too),
``and``/``or``/``not``, and ``abs``, ``min``, ``max``, ``sqrt``, ``exp``, ``log``.

The grid is evaluated with NumPy (the ``fast`` extra).
"""

from __future__ import annotations

import ast
import importlib
import math
import re
from collections.abc import Callable
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ppe.core.result import SolverError

__all__ = [
    "MAX_GRID_POINTS",
    "ContinuousResult",
    "ContinuousSpec",
    "solve_continuous",
]

MAX_GRID_POINTS = 4_000_000
MAX_BINS = 65_536


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Uniform(_Model):
    dist: Literal["uniform"] = "uniform"
    low: float = 0.0
    high: float = 1.0

    def bounds(self) -> tuple[float, float]:
        return self.low, self.high

    def cdf(self, x: float) -> float:
        return min(1.0, max(0.0, (x - self.low) / (self.high - self.low)))


class Triangular(_Model):
    dist: Literal["triangular"] = "triangular"
    low: float = 0.0
    mode: float = 0.5
    high: float = 1.0

    def bounds(self) -> tuple[float, float]:
        return self.low, self.high

    def cdf(self, x: float) -> float:
        a, c, b = self.low, self.mode, self.high
        if x <= a:
            return 0.0
        if x >= b:
            return 1.0
        if x <= c:
            return (x - a) ** 2 / ((b - a) * (c - a)) if c > a else 0.0
        return 1 - (b - x) ** 2 / ((b - a) * (b - c))


class Normal(_Model):
    """A normal distribution truncated to ``[low, high]`` (default: mean ± 6 sd)."""

    dist: Literal["normal"] = "normal"
    mean: float = 0.0
    sd: float = Field(1.0, gt=0)
    low: float | None = None
    high: float | None = None

    def bounds(self) -> tuple[float, float]:
        lo = self.mean - 6 * self.sd if self.low is None else self.low
        hi = self.mean + 6 * self.sd if self.high is None else self.high
        return lo, hi

    def _phi(self, x: float) -> float:
        return 0.5 * (1 + math.erf((x - self.mean) / (self.sd * math.sqrt(2))))

    def cdf(self, x: float) -> float:
        lo, hi = self.bounds()
        a, b = self._phi(lo), self._phi(hi)
        return min(1.0, max(0.0, (self._phi(x) - a) / (b - a)))


class Exponential(_Model):
    """An exponential distribution truncated to ``[0, high]`` (default: 30 / rate)."""

    dist: Literal["exponential"] = "exponential"
    rate: float = Field(1.0, gt=0)
    high: float | None = None

    def bounds(self) -> tuple[float, float]:
        return 0.0, 30 / self.rate if self.high is None else self.high

    def cdf(self, x: float) -> float:
        hi = self.bounds()[1]
        x = min(max(x, 0.0), hi)
        return (1 - math.exp(-self.rate * x)) / (1 - math.exp(-self.rate * hi))


class Beta(_Model):
    dist: Literal["beta"] = "beta"
    a: float = Field(2.0, gt=0)
    b: float = Field(2.0, gt=0)

    def bounds(self) -> tuple[float, float]:
        return 0.0, 1.0

    def cdf(self, x: float) -> float:
        return _beta_cdf(min(1.0, max(0.0, x)), self.a, self.b)


Distribution = Annotated[
    Uniform | Triangular | Normal | Exponential | Beta, Field(discriminator="dist")
]

_NAME = re.compile(r"^[A-Za-z_]\w{0,31}$")
_QUERY = re.compile(r"^\s*([PE])\s*\((.*)\)\s*$", re.S)


class ContinuousSpec(_Model):
    """Variables with bounded continuous distributions and a ``P(...)``/``E(...)`` query."""

    kind: Literal["continuous"] = "continuous"
    variables: dict[str, Distribution] = Field(min_length=1, max_length=6)
    query: str = Field(min_length=4, max_length=500)
    bins: int | None = Field(None, ge=4, le=MAX_BINS)

    @model_validator(mode="after")
    def _check(self) -> ContinuousSpec:
        for name, d in self.variables.items():
            if not _NAME.match(name) or name in _FUNCS:
                raise ValueError(f"{name!r} is not a valid variable name")
            lo, hi = d.bounds()
            if not (math.isfinite(lo) and math.isfinite(hi) and lo < hi):
                raise ValueError(f"{name!r} needs finite bounds with low < high")
            if isinstance(d, Triangular) and not lo <= d.mode <= hi:
                raise ValueError(f"{name!r}: the mode must lie between low and high")
        _parse_query(self.query, set(self.variables))
        return self


class ContinuousResult(BaseModel):
    kind: Literal["probability", "expectation"]
    estimate: float
    error_estimate: float
    coarse: float
    fine: float
    bins: int
    grid_points: int
    method: str = "midpoint grid, refined once (Richardson extrapolation for smooth means)"


# ── Query parsing ────────────────────────────────────────────────────────────

_FUNCS = {"abs", "min", "max", "sqrt", "exp", "log"}
_BIN = {ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow}
_CMP = {ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Eq, ast.NotEq}


def _split_condition(body: str) -> tuple[str, str | None]:
    depth = 0
    for i, ch in enumerate(body):
        depth += (ch in "([" and 1) or (ch in ")]" and -1) or 0
        if ch == "|" and depth == 0:
            return body[:i], body[i + 1 :]
    return body, None


def _parse_expr(src: str, names: set[str]) -> ast.expr:
    try:
        tree = ast.parse(src.strip(), mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"cannot parse {src.strip()!r}: {exc.msg}") from None
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            if node.id not in names and node.id not in _FUNCS:
                raise ValueError(f"unknown name {node.id!r}; variables are {sorted(names)}")
        elif isinstance(node, ast.Call):
            if not (isinstance(node.func, ast.Name) and node.func.id in _FUNCS) or node.keywords:
                raise ValueError("only abs, min, max, sqrt, exp and log can be called")
        elif isinstance(node, ast.Constant):
            if not isinstance(node.value, (int, float)) or isinstance(node.value, bool):
                raise ValueError("only numeric constants are allowed")
        elif isinstance(node, ast.BinOp):
            if type(node.op) not in _BIN:
                raise ValueError("only + - * / ** are allowed")
        elif isinstance(node, ast.Compare):
            if any(type(op) not in _CMP for op in node.ops):
                raise ValueError("only < <= > >= == != comparisons are allowed")
        elif not isinstance(
            node,
            (
                ast.Expression,
                ast.UnaryOp,
                ast.BoolOp,
                ast.Load,
                ast.USub,
                ast.UAdd,
                ast.Not,
                ast.And,
                ast.Or,
                *(op for op in _BIN),
                *(op for op in _CMP),
            ),
        ):
            raise ValueError(f"{type(node).__name__} is not allowed in a query")
    return tree.body


def _parse_query(q: str, names: set[str]) -> tuple[str, ast.expr, ast.expr | None]:
    m = _QUERY.match(q)
    if not m:
        raise ValueError(
            "the query must look like P(event) or E(expression), with an optional '| condition'"
        )
    target, cond = _split_condition(m.group(2))
    return (
        m.group(1),
        _parse_expr(target, names),
        (_parse_expr(cond, names) if cond is not None else None),
    )


def _evaluator(np: Any, env: dict[str, Any]) -> Callable[[ast.expr], Any]:
    funcs: dict[str, Callable[..., Any]] = {
        "abs": np.abs,
        "sqrt": np.sqrt,
        "exp": np.exp,
        "log": np.log,
        "min": lambda *a: _fold(np.minimum, a),
        "max": lambda *a: _fold(np.maximum, a),
    }
    cmp = {
        ast.Lt: np.less,
        ast.LtE: np.less_equal,
        ast.Gt: np.greater,
        ast.GtE: np.greater_equal,
        ast.Eq: np.equal,
        ast.NotEq: np.not_equal,
    }
    binop = {
        ast.Add: np.add,
        ast.Sub: np.subtract,
        ast.Mult: np.multiply,
        ast.Div: np.divide,
        ast.Pow: np.power,
    }

    def ev(n: ast.expr) -> Any:
        if isinstance(n, ast.Constant):
            return float(n.value)  # type: ignore[arg-type]
        if isinstance(n, ast.Name):
            return env[n.id]
        if isinstance(n, ast.UnaryOp):
            v = ev(n.operand)
            return (
                np.logical_not(v)
                if isinstance(n.op, ast.Not)
                else (-v if isinstance(n.op, ast.USub) else v)
            )
        if isinstance(n, ast.BinOp):
            return binop[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.BoolOp):
            f = np.logical_and if isinstance(n.op, ast.And) else np.logical_or
            return _fold(f, [ev(v) for v in n.values])
        if isinstance(n, ast.Compare):
            out, left = True, ev(n.left)
            for op, right_node in zip(n.ops, n.comparators, strict=True):
                right = ev(right_node)
                out = np.logical_and(out, cmp[type(op)](left, right))
                left = right
            return out
        assert isinstance(n, ast.Call)
        assert isinstance(n.func, ast.Name)
        return funcs[n.func.id](*[ev(a) for a in n.args])

    return ev


def _fold(f: Callable[[Any, Any], Any], xs: Any) -> Any:
    xs = list(xs)
    if not xs:
        raise ValueError("min and max need at least one argument")
    out = xs[0]
    for x in xs[1:]:
        out = f(out, x)
    return out


# ── Solving ──────────────────────────────────────────────────────────────────


def _grid_answer(
    np: Any, spec: ContinuousSpec, n: int, parsed: tuple[str, ast.expr, ast.expr | None]
) -> float:
    names = list(spec.variables)
    k = len(names)
    env: dict[str, Any] = {}
    weight: Any = 1.0
    for i, name in enumerate(names):
        d = spec.variables[name]
        lo, hi = d.bounds()
        edges = np.linspace(lo, hi, n + 1)
        mass = np.diff(np.array([d.cdf(float(e)) for e in edges]))
        shape = [1] * k
        shape[i] = n
        env[name] = ((edges[:-1] + edges[1:]) / 2).reshape(shape)
        weight = weight * mass.reshape(shape)
    weight = np.broadcast_to(weight, (n,) * k)
    kind, target, cond = parsed
    ev = _evaluator(np, env)
    with np.errstate(all="ignore"):
        w = weight * np.broadcast_to(ev(cond), weight.shape) if cond is not None else weight
        total = float(w.sum())
        if total <= 0:
            raise SolverError("undefined", "the condition has probability 0")
        val = np.broadcast_to(ev(target), weight.shape).astype(float)
        if kind == "E" and not np.all(np.isfinite(val[w > 0])):
            raise SolverError("undefined", "the expression is not finite on the whole range")
        return float((w * val).sum() / total)


def solve_continuous(spec: ContinuousSpec) -> ContinuousResult:
    """Estimate the query on a grid of ``bins`` and ``2·bins`` per variable."""
    try:
        np: Any = importlib.import_module("numpy")
    except ImportError as exc:  # pragma: no cover - numpy is installed in CI
        raise SolverError(
            "needs_numpy",
            "continuous puzzles need NumPy: pip install 'probability-puzzle-engine[fast]'",
        ) from exc
    parsed = _parse_query(spec.query, set(spec.variables))
    k = len(spec.variables)
    fine = spec.bins or min(MAX_BINS, max(8, int(MAX_GRID_POINTS ** (1 / k))))
    fine += fine % 2
    if fine**k > MAX_GRID_POINTS:
        raise SolverError(
            "too_large",
            f"{fine} bins for {k} variables is {fine**k:,} grid points, above "
            f"{MAX_GRID_POINTS:,}; use fewer bins",
        )
    a_coarse = _grid_answer(np, spec, fine // 2, parsed)
    a_fine = _grid_answer(np, spec, fine, parsed)
    if parsed[0] == "P" or parsed[2] is not None or _has_compare(parsed[1]):
        # Indicator boundaries give an error that swings with where the boundary
        # falls inside a bin, so extrapolation is unreliable: report the fine grid
        # and use twice the coarse-to-fine change as a conservative error estimate.
        estimate, error = a_fine, 2 * abs(a_fine - a_coarse)
    else:
        # Smooth integrands: the midpoint rule's error is O(h²), so one Richardson
        # step removes the leading term.
        estimate = a_fine + (a_fine - a_coarse) / 3
        error = abs(estimate - a_fine)
    return ContinuousResult(
        kind="probability" if parsed[0] == "P" else "expectation",
        estimate=estimate,
        error_estimate=error,
        coarse=a_coarse,
        fine=a_fine,
        bins=fine,
        grid_points=fine**k,
    )


def _has_compare(node: ast.expr) -> bool:
    return any(isinstance(n, (ast.Compare, ast.BoolOp)) for n in ast.walk(node))


# ── Regularised incomplete beta (for the Beta CDF) ───────────────────────────


def _beta_cdf(x: float, a: float, b: float) -> float:
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    lbeta = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
    front = math.exp(lbeta + a * math.log(x) + b * math.log1p(-x))
    if x < (a + 1) / (a + b + 2):
        return front * _beta_cf(x, a, b) / a
    return 1 - front * _beta_cf(1 - x, b, a) / b


def _beta_cf(x: float, a: float, b: float) -> float:
    """Continued fraction for the incomplete beta function (Lentz's method)."""
    tiny = 1e-300
    c, d = 1.0, 1 - (a + b) * x / (a + 1)
    d = 1 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        for num in (
            m * (b - m) * x / ((a + m2 - 1) * (a + m2)),
            -(a + m) * (a + b + m) * x / ((a + m2) * (a + m2 + 1)),
        ):
            d = 1 + num * d
            d = 1 / (d if abs(d) > tiny else tiny)
            c = 1 + num / c
            c = c if abs(c) > tiny else tiny
            h *= d * c
        if abs(d * c - 1) < 1e-15:
            break
    return h
