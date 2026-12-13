# Changelog

All notable changes are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[semantic versioning](https://semver.org) (see the [stability policy](docs/stability.md)).

## [Unreleased]

## [1.1.0] - 2026-12-13

### Added

- **Markov chains**: absorbing chains and waiting-for-a-pattern puzzles (expected flips
  until HH, Penney's game, gambler's ruin) solved exactly over fractions, with the
  first-step equations. `ppe markov`, `POST /v1/markov`, `ppe.solve_markov`.
- **Continuous distributions**: uniform, triangular, normal, exponential and beta
  variables (bounded or truncated), with `P(...)` and `E(...)` queries estimated on a
  refined grid with an error estimate. `ppe continuous`, `POST /v1/continuous`,
  `ppe.solve_continuous`.
- **Puzzle of the day**: one deterministic puzzle per date, with a daily streak in the
  web UI. `ppe daily`, `GET /v1/daily`, `ppe.daily_puzzle`.
- **Anki export**: generated or library puzzles as an Anki import file with answers and
  explanations. `ppe anki`, `GET /v1/export/anki`, `ppe.anki_deck`, and download buttons
  in the web UI.
- A *Chains & continuous* tab in the web UI and the playground.
- The release workflow fills in a GitHub release that was created by hand instead of
  failing.

### Fixed

- Generated questions that start with a variable name now start with a capital
  ("Variable coin is chosen uniformly…").
- Changing the `#tab` part of the address switches tabs in the web UI.

## [1.0.0] - 2026-12-12

The first stable release: the work described in [ROADMAP.md](ROADMAP.md).

### Added

- **DSL**: weighted and conditional (`parents` + `cpt`) variables, draws without
  replacement (ordered or as hands), expressions (`sum`, `count`, `max`, `min`, `+`,
  `-`, `*`, `abs`, indicators), events (`in_set`, `var_cmp`, `compare`, `all_distinct`,
  `increasing`, `run`, `multiplicities`, `max_cmp`, `min_cmp`, `and`, `or`, `not`),
  expectation, variance and distribution queries, `schema_version` with migration, and
  a semantic validator whose errors name the path of the problem.
- **Text syntax** such as `P(d1 + d2 == 7 | d1 != d2)` and `E[max(d1..d3)]`, with a
  printer that turns any puzzle back into text.
- **Solvers**: exact rational arithmetic everywhere; symmetry reduction over
  exchangeable variables; dynamic programming over sufficient statistics (P(sum of
  100d6 ≥ 400) exactly in about 60 ms); a cost-based planner that reports the method
  and the reason.
- **Monte Carlo**: likelihood weighting for pinned evidence, delta-method intervals,
  effective sample size, `target_halfwidth` early stopping, `max_seconds`, and a
  vectorised NumPy engine (the `fast` extra), 15–50 times faster.
- **Explanations** as structured steps (variables, sample space, condition, Bayes'
  rule with LaTeX, the DP recurrence, the result and the common wrong answer), in text,
  Markdown or JSON.
- **Generation**: seven families (coins, dice, cards, urns, Bayes, streaks, expected
  value), a non-triviality filter, a difficulty score with a trap score calibrated on the
  golden puzzles, English rendering and canonical-form deduplication.
- **Golden library** of 35 classic puzzles with published answers, all reproduced
  exactly by every applicable solver.
- **`ppe` command line**: `solve`, `explain`, `generate`, `library`, `serve`,
  `--version`.
- **REST API** under `/v1` with typed responses, one error shape, a body-size limit and
  per-request timeouts; `ppe.service` exposes the same operations without FastAPI.
- **Web UI** rewritten: text queries, a variable and draw editor, exact versus Monte
  Carlo comparison, step-by-step explanations rendered with KaTeX, a practice mode with
  exact grading, hints and adaptive difficulty, the golden library, and WCAG 2.1 AA
  accessibility in light and dark themes.
- **Playground**: the web UI running the solver in the browser through Pyodide, built
  by `scripts/build_playground.py`.
- Documentation site (MkDocs Material), benchmark suite, Dockerfile and compose file,
  CI for lint, strict typing, tests on Python 3.10–3.14, packaging and the browser,
  and a release workflow.

### Changed

- The repository layout is flat (`src/ppe`), built with Hatchling.
- Answers are exact fractions; probabilities are `null` when the condition is
  impossible, instead of 0.
- Old routes (`/solve/exact`, `/solve/monte_carlo`, `/solve/explain`,
  `/generate/coin`, `/generate/dice`, `/health`) still work but are hidden from the
  OpenAPI schema; use the `/v1` routes.

### Fixed

- Cross-site scripting through share links in the web UI: every value is now written
  with `textContent` or `.value`.
- Text queries reject names that are neither a variable nor a value, instead of
  silently answering 0.
- Generated puzzles are no longer trivial (36% were before).

## [0.1.0]

- First version: exact enumeration and Monte Carlo for coin and dice puzzles,
  `count_eq`, `value_eq` and `sum_eq` constraints, explanations, coin and dice
  generators, a FastAPI server and a single-page UI.

[Unreleased]: https://github.com/Space-Paragon1/Probability-puzzle-Engine/compare/v1.1.0...HEAD
[1.1.0]: https://github.com/Space-Paragon1/Probability-puzzle-Engine/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/Space-Paragon1/Probability-puzzle-Engine/releases/tag/v1.0.0
[0.1.0]: https://github.com/Space-Paragon1/Probability-puzzle-Engine/tree/dae61cb
