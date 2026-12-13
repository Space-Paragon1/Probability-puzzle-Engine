"""Probability Puzzle Engine: solve, generate and explain discrete probability puzzles.

The stable public API is :func:`solve`, :func:`explain`, :func:`parse`,
:func:`generate` and the DSL models in :mod:`ppe.dsl.schema` (schema version 1).

>>> from ppe import parse, solve
>>> solve(parse("P(d1 + d2 == 7)", dice=2)).fraction
Fraction(1, 6)
"""

from ppe.continuous import ContinuousSpec, solve_continuous
from ppe.daily import daily_puzzle
from ppe.dsl.schema import SCHEMA_VERSION, PuzzleSpec
from ppe.export import anki_deck
from ppe.generate import generate, generate_batch
from ppe.markov import ChainSpec, PatternSpec, solve_markov
from ppe.solve import explain, parse, solve

__version__ = "1.1.0"

__all__ = [
    "SCHEMA_VERSION",
    "ChainSpec",
    "ContinuousSpec",
    "PatternSpec",
    "PuzzleSpec",
    "__version__",
    "anki_deck",
    "daily_puzzle",
    "explain",
    "generate",
    "generate_batch",
    "parse",
    "solve",
    "solve_continuous",
    "solve_markov",
]
