# Contributing

Thanks for helping. Bug reports, puzzles the engine gets wrong, and pull requests are
all welcome.

## Set up

```console
git clone https://github.com/Space-Paragon1/Probability-puzzle-Engine
cd Probability-puzzle-Engine
python -m venv .venv && . .venv/bin/activate
make install          # pip install -e ".[dev]" and pre-commit hooks
make check            # lint, strict mypy and the tests
```

Browser tests need Playwright: `pip install playwright && python -m playwright install
chromium`, then `make test-e2e`.

## Ground rules

- **Correctness first.** A new solver or optimisation must agree with plain enumeration.
  Add a property test (Hypothesis) that compares them on small instances.
- **New DSL nodes** need: the schema model, the semantic check, the evaluator, the text
  parser and printer (round-trip tested), the NumPy evaluator, an entry in
  `docs/dsl.md`, and tests.
- **Golden puzzles** (`src/ppe/library.py`) must cite where the answer was published.
- Keep `ruff check`, `ruff format --check` and `mypy` (strict) clean, and branch
  coverage at or above 90%.
- User-visible changes get a line in `CHANGELOG.md` under *Unreleased*.

## Pull requests

Keep each pull request to one change, describe what it does and how you tested it, and
link the issue it closes. CI must pass before review.

## Reporting a wrong answer

Open an issue with the puzzle (JSON, or the text query and the variables), the answer
the engine gives, the answer you expect, and where that answer comes from.

By contributing you agree that your work is released under the project's MIT license,
and that you follow the [code of conduct](CODE_OF_CONDUCT.md).
