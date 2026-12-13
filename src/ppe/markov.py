"""Markov chains with absorbing states, and waiting-for-a-pattern puzzles.

Two kinds of puzzle share one exact solver:

* ``chain``: states with weighted transitions and a start state. States that never
  leave (no outgoing transitions, or only a self-loop) are absorbing. The solver
  returns the probability of ending in each absorbing state and the expected number
  of steps until absorption.
* ``patterns``: independent draws from an alphabet (fair coin by default) until one
  of the patterns appears, such as "expected flips until HH" or "HTH before HHT"
  (Penney's game). The patterns are compiled into a chain whose states are the
  longest pattern prefix seen so far.

Everything is solved with exact fractions by Gauss-Jordan elimination on
``(I - Q) x = b``, the standard first-step equations.
"""

from __future__ import annotations

from fractions import Fraction
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ppe.core.result import SolverError, format_fraction
from ppe.dsl.schema import Weight, parse_weight

__all__ = [
    "MAX_MARKOV_STATES",
    "ChainSpec",
    "MarkovResult",
    "MarkovSpec",
    "PatternSpec",
    "solve_markov",
]

MAX_MARKOV_STATES = 2_000
START = "start"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ChainSpec(_Model):
    """A chain given as ``{state: {next_state: weight}}`` and a start state."""

    kind: Literal["chain"] = "chain"
    transitions: dict[str, dict[str, Weight]] = Field(min_length=1)
    start: str

    @model_validator(mode="after")
    def _check(self) -> ChainSpec:
        for s, row in self.transitions.items():
            if not s:
                raise ValueError("state names must not be empty")
            ws = {t: parse_weight(w) for t, w in row.items()}
            if any(w < 0 for w in ws.values()):
                raise ValueError(f"state {s!r} has a negative transition weight")
            if row and sum(ws.values()) == 0:
                raise ValueError(f"the transitions out of {s!r} all have weight 0")
        if self.start not in self.states():
            raise ValueError(f"start state {self.start!r} is not a state of the chain")
        if len(self.states()) > MAX_MARKOV_STATES:
            raise ValueError(f"the chain has more than {MAX_MARKOV_STATES:,} states")
        return self

    def states(self) -> list[str]:
        seen = dict.fromkeys(self.transitions)
        for row in self.transitions.values():
            seen.update(dict.fromkeys(row))
        return list(seen)

    def probabilities(self) -> dict[str, dict[str, Fraction]]:
        out: dict[str, dict[str, Fraction]] = {}
        for s in self.states():
            row = {t: parse_weight(w) for t, w in self.transitions.get(s, {}).items()}
            total = sum(row.values(), Fraction(0))
            out[s] = {t: w / total for t, w in row.items() if w} if total else {}
        return out


def _fair_coin() -> dict[str, Weight]:
    return {"H": 1, "T": 1}


class PatternSpec(_Model):
    """Draw symbols until one of ``patterns`` appears as a run of consecutive draws."""

    kind: Literal["patterns"] = "patterns"
    alphabet: dict[str, Weight] = Field(default_factory=lambda: _fair_coin())
    patterns: list[str] = Field(min_length=1, max_length=32)

    @model_validator(mode="after")
    def _check(self) -> PatternSpec:
        if len(self.alphabet) < 2:
            raise ValueError("the alphabet needs at least two symbols")
        for sym, w in self.alphabet.items():
            if len(sym) != 1:
                raise ValueError(f"alphabet symbols must be single characters, not {sym!r}")
            if parse_weight(w) <= 0:
                raise ValueError(f"symbol {sym!r} needs a positive weight")
        if len(set(self.patterns)) != len(self.patterns):
            raise ValueError("patterns must be distinct")
        for p in self.patterns:
            if not p or len(p) > 64:
                raise ValueError("each pattern needs 1 to 64 symbols")
            bad = sorted(set(p) - set(self.alphabet))
            if bad:
                raise ValueError(f"pattern {p!r} uses {bad[0]!r}, which is not in the alphabet")
        for a in self.patterns:
            for b in self.patterns:
                if a != b and a in b:
                    raise ValueError(f"pattern {b!r} contains {a!r}, so {a!r} always appears first")
        return self

    def state_count(self) -> int:
        """States of the compiled chain: every proper prefix, plus one per pattern."""
        return len({p[:i] for p in self.patterns for i in range(len(p))}) + len(self.patterns)

    def to_chain(self) -> ChainSpec:
        """Compile to a chain over pattern prefixes (an Aho-Corasick automaton)."""
        prefixes = {p[:i] for p in self.patterns for i in range(len(p))}
        trans: dict[str, dict[str, Weight]] = {}
        for pre in sorted(prefixes, key=lambda s: (len(s), s)):
            row: dict[str, Fraction] = {}
            for sym, w in self.alphabet.items():
                nxt = _advance(pre + sym, self.patterns, prefixes)
                row[nxt] = row.get(nxt, Fraction(0)) + parse_weight(w)
            trans[_label(pre)] = {k: str(v) for k, v in row.items()}
        return ChainSpec(transitions=trans, start=START)


MarkovSpec = Annotated[ChainSpec | PatternSpec, Field(discriminator="kind")]


def _label(prefix: str) -> str:
    return prefix or START


def _advance(word: str, patterns: list[str], prefixes: set[str]) -> str:
    for p in patterns:
        if word.endswith(p):
            return p  # absorbing state named after the pattern
    for i in range(len(word) + 1):
        if word[i:] in prefixes:
            return _label(word[i:])
    return START  # pragma: no cover - the empty prefix always matches


class MarkovResult(BaseModel):
    """Exact answers for a Markov puzzle; fractions are strings such as ``"5/8"``."""

    absorption: dict[str, str]
    absorption_float: dict[str, float]
    expected_steps: str
    expected_steps_float: float
    transient_states: list[str]
    absorbing_states: list[str]
    equations: list[str]


def solve_markov(spec: ChainSpec | PatternSpec) -> MarkovResult:
    """Absorption probabilities and expected steps, from the chain's start state."""
    size = spec.state_count() if isinstance(spec, PatternSpec) else len(spec.states())
    if size > MAX_MARKOV_STATES:
        raise SolverError("too_large", f"the chain has more than {MAX_MARKOV_STATES:,} states")
    chain = spec.to_chain() if isinstance(spec, PatternSpec) else spec
    probs_of = chain.probabilities()
    absorbing = [s for s, row in probs_of.items() if not row or set(row) == {s}]
    if chain.start in absorbing:
        return _result({chain.start: Fraction(1)}, Fraction(0), [], absorbing, [])
    if not absorbing:
        raise SolverError("never_absorbed", "the chain has no absorbing state")
    transient = _reachable(probs_of, chain.start, set(absorbing))
    stuck = [s for s in transient if not _reaches(probs_of, s, set(absorbing))]
    if stuck:
        raise SolverError(
            "never_absorbed",
            f"from state {stuck[0]!r} the chain can never reach an absorbing state",
        )
    idx = {s: i for i, s in enumerate(transient)}
    n = len(transient)
    reach = [a for a in absorbing if any(a in probs_of[s] for s in transient)]
    # Columns: one per absorbing state, then the expected-steps right-hand side.
    lhs = [[Fraction(int(i == j)) for j in range(n)] for i in range(n)]
    rhs = [[Fraction(0)] * (len(reach) + 1) for _ in range(n)]
    for s in transient:
        i = idx[s]
        for t, p in probs_of[s].items():
            if t in idx:
                lhs[i][idx[t]] -= p
            else:
                rhs[i][reach.index(t)] += p
        rhs[i][-1] = Fraction(1)
    sol = _gauss_jordan(lhs, rhs)
    row = sol[idx[chain.start]]
    probs = {a: row[k] for k, a in enumerate(reach)}
    return _result(probs, row[-1], transient, reach, _equations(probs_of, transient))


def _result(
    probs: dict[str, Fraction],
    steps: Fraction,
    transient: list[str],
    absorbing: list[str],
    equations: list[str],
) -> MarkovResult:
    return MarkovResult(
        absorption={a: format_fraction(p) or "0" for a, p in probs.items()},
        absorption_float={a: float(p) for a, p in probs.items()},
        expected_steps=format_fraction(steps) or "0",
        expected_steps_float=float(steps),
        transient_states=transient,
        absorbing_states=absorbing,
        equations=equations,
    )


def _reachable(probs_of: dict[str, dict[str, Fraction]], start: str, stop: set[str]) -> list[str]:
    order, todo, seen = [], [start], {start}
    while todo:
        s = todo.pop(0)
        order.append(s)
        for t in probs_of[s]:
            if t not in seen and t not in stop:
                seen.add(t)
                todo.append(t)
    return order


def _reaches(probs_of: dict[str, dict[str, Fraction]], s: str, targets: set[str]) -> bool:
    seen, todo = {s}, [s]
    while todo:
        for t in probs_of[todo.pop()]:
            if t in targets:
                return True
            if t not in seen:
                seen.add(t)
                todo.append(t)
    return False


def _gauss_jordan(lhs: list[list[Fraction]], rhs: list[list[Fraction]]) -> list[list[Fraction]]:
    n = len(lhs)
    aug = [a + b for a, b in zip(lhs, rhs, strict=True)]
    for c in range(n):
        piv = next(r for r in range(c, n) if aug[r][c] != 0)
        aug[c], aug[piv] = aug[piv], aug[c]
        inv = 1 / aug[c][c]
        aug[c] = [v * inv for v in aug[c]]
        for r in range(n):
            if r != c and aug[r][c] != 0:
                f = aug[r][c]
                aug[r] = [x - f * y for x, y in zip(aug[r], aug[c], strict=True)]
    return [row[n:] for row in aug]


def _equations(probs_of: dict[str, dict[str, Fraction]], transient: list[str]) -> list[str]:
    """First-step equations for the expected steps, e.g. ``E[H] = 1 + 1/2·E[start]``."""
    out = []
    tset = set(transient)
    for s in transient[:50]:
        terms = [f"{format_fraction(p)}·E[{t}]" for t, p in probs_of[s].items() if t in tset]
        out.append(f"E[{s}] = 1" + "".join(f" + {t}" for t in terms))
    return out
