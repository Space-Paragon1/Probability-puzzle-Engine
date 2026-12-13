# Roadmap

This is the plan for the Probability Puzzle Engine from 0.1.0 to **1.0.0**. Work goes
through the phases in order, top to bottom.

## Goal

The goal is an engine that solves, generates and explains discrete probability puzzles,
with answers you can trust and a demo anyone can open in a browser.

"Top tier" means the project is:

- **Correct.** Answers are exact fractions. Each answer is checked by an independent
  method, and an impossible condition is reported as undefined, never as `0`.
- **Expressive.** It covers the puzzles asked in quant interviews: coins and dice, cards
  and urns drawn without replacement, Bayes problems, runs, and expected values.
- **Fast.** It goes beyond brute force. Sums and counts over 100 dice are solved exactly,
  and the speed is measured and published.
- **Worth practising with.** Generated puzzles are non-trivial and have a difficulty
  score. Each one reads like an interview question and comes with a step-by-step
  explanation.
- **Easy to use.** Install it with `pip`, run it from a CLI, or use the playground in
  the browser with no server. A docs site covers the DSL.
- **Maintained in the open.** It has CI, strict typing, a changelog, a release workflow
  and contributor guides, to the same standard as Market-Microstructure-Simulator and
  Event-Driven-Trading-System.

## Scope

**In scope:** finite discrete sample spaces; independent and dependent variables
(including draws without replacement); conditional probability, expectation and full
distributions; puzzle generation; explanations; Python API, REST API, CLI and browser
playground.

**Out of scope before 1.0:** continuous distributions, infinite or unbounded processes
(gambler's ruin without a cap, for example), symbolic algebra in general, and puzzles
written by an LLM.

## Definition of done

An item is done when:

- it is implemented and covered by tests;
- it passes `make check` (ruff, mypy `--strict`, branch coverage of at least 90%);
- it is merged to `main`.

Every release phase also updates the README and CHANGELOG. Items marked **needs you**
wait on an action only the maintainer can take. Work on later items continues
meanwhile. New ideas go to [After 1.0](#after-10) unless the maintainer moves them into
a phase.

| Marker | Meaning |
|---|---|
| ✅ | Done: acceptance met and on `main` |
| 🚧 | In progress |
| ⬜ | To do |

## Where things stand (audit, 2026-12-12)

The core idea works. The solvers are small and readable, and all 71 tests pass. The audit
found the following problems:

| Area | Finding | Evidence |
|---|---|---|
| Security | **DOM XSS through share links.** `?p=` is base64 JSON, and constraint fields are put into `value="${...}"` without escaping. `escapeHtml` doesn't escape quotes and isn't called on those fields. A crafted link runs script. | `static/index.html:739-749`, `:627` |
| Correctness | An impossible condition returns `probability: 0.0` with status 200. It should return *undefined*. | `/solve/exact` with `given = 0` |
| Correctness | Duplicate variable names are accepted silently and give a wrong answer. | 3 vars named `c1,c2,c1` → `total: 8`, `hit: 2` |
| Correctness | An unknown variable, or a sum over the `H`/`T` domain, gives a **500** instead of a 422. | `KeyError` / `ValueError` in `constraint.py` |
| Correctness | The "exact" solver uses floats. A three-way 1/3 split returns `0.3333333333333333`. | `exact.py` |
| Robustness | There is no limit on the size of the state space. `/generate/dice` can emit 20¹⁰ ≈ 10¹³ states, and solving that ties up a worker for good. | `api/main.py` |
| Generators | **36%** of generated 4-coin puzzles and **17%** of 2d6 puzzles have an answer of exactly 0 or 1. | 500 and 300 seeds |
| Repo | The project is nested one directory deep, with a second LICENSE. 27 `__pycache__` and `egg-info` files are committed. There's no `.gitignore` and the default branch is `PBB`. `Test_run1` is empty, and the screenshot names don't match each other. | `git ls-files` |
| Tooling | The project has no CI, linter, type checker, changelog or `__version__`. | – |

## Status at a glance

| Phase | Release | Status |
|---|---|---|
| 0. Repo hygiene and the security fix | 0.1.1 | ✅ |
| 1. Tooling and CI | 0.1.1 | ✅ |
| 2. Correctness | 0.2.0 | ✅ |
| 3. Expressive DSL | 0.3.0 | ✅ |
| 4. Solver performance | 0.4.0 | ✅ |
| 5. Puzzle generation and CLI | 0.5.0 | ✅ |
| 6. Explanations and practice mode | 0.6.0 | ✅ |
| 7. Distribution, docs and playground | 1.0.0 | ✅ |
| 8. Community and 1.0.0 | 1.0.0 | 🚧 tag v1.0.0 |

---

## Phase 0: Repo hygiene and the security fix (0.1.1)

- [x] ✅ **0.1 Fix the share-link XSS.** Escape `"` and `'` in `escapeHtml`, and use it on
      every interpolated value. Better still, build the inputs with
      `createElement` + `.value` and stop using `innerHTML`. Validate decoded `?p=`
      against the schema before rendering it, and switch `btoa`/`atob` to a UTF-8-safe
      encoding. *Acceptance:* a share link whose constraint value is
      `" autofocus onfocus=alert(1) x="` renders as plain text. A Playwright test
      covers this.
- [x] ✅ **0.2 Flatten the repo.** Move `Probability-puzzle-Engine/*` to the repo root and
      delete the duplicate LICENSE. *Acceptance:* `pip install -e .[dev] && pytest` works
      from the root of a fresh clone.
- [x] ✅ **0.3 Add a `.gitignore` and untrack build output.** Ignore `__pycache__/`,
      `*.egg-info/`, `.DS_Store`, `.venv/` and the tool caches, and remove the 27
      tracked artifacts. *Acceptance:* `git ls-files | grep -E 'pycache|egg-info|DS_Store'`
      is empty.
- [x] ✅ **0.4 Tidy the assets.** Delete the empty `Test_run1`. Move the screenshots to
      `docs/images/` with descriptive names (`ui-compare-mode.png`, ...) and use them
      in the README.
- [x] ✅ **0.5 Rename the default branch from `PBB` to `main`** (**needs you**: GitHub →
      Settings → Branches).
- [x] ✅ **0.6 Packaging metadata.** Switch to Hatchling and read the version from
      `ppe/__init__.py:__version__`. Add authors, readme, PEP 639 license, classifiers
      and project URLs, and a `py.typed` marker.
- [x] ✅ **0.7 README.** Replace its roadmap section with a link to this file. Make the
      README read the test count from CI instead of hard-coding "71".

## Phase 1: Tooling and CI (0.1.1)

- [x] ✅ **1.1 Lint and format with ruff**, using the rule set from
      Market-Microstructure-Simulator. This also clears up the unused imports
      (`math` in `explanation.py`, `field` in `exact.py`) and the `List`/`Optional`
      style from before 3.10.
- [x] ✅ **1.2 Strict mypy.** *Acceptance:* `mypy --strict src/ppe` passes, including a
      typed `_eval_constraint` (the `c` parameter is currently untyped).
- [x] ✅ **1.3 Coverage floor.** Fail the build below 90% branch coverage, and add API
      tests with `TestClient` (there are none at the moment).
- [x] ✅ **1.4 GitHub Actions.** Lint and type-check on one Python version. Run tests on
      Python 3.10–3.14. Add a package job: build the wheel, run `twine check`, and
      import from a clean venv. Add a frontend job: Playwright smoke tests of the UI.
- [x] ✅ **1.5 Supporting tooling.** Add a `Makefile` (`check`, `test`, `serve`, `bench`),
      a pre-commit config and Dependabot for pip and Actions.

## Phase 2: Correctness (0.2.0)

Every answer must be exact, defined, and checked against a second method.

- [x] ✅ **2.1 Exact rational arithmetic.** Use `fractions.Fraction` throughout the exact
      solver. Weights can be written as `"1/3"` or as decimals. Responses include both
      `probability` (a float) and `fraction` (for example `"1/3"`). The explanation's
      fraction uses the weighted mass, not the raw counts. *Acceptance:* a weighted
      three-way 1/3 split returns exactly `"1/3"`.
- [x] ✅ **2.2 Undefined conditioning.** When P(given) = 0, the exact solver returns
      `probability: null` with `status: "undefined_condition"`. Monte Carlo with
      `given_hits == 0` returns no estimate, plus a warning about the rejection rate.
- [x] ✅ **2.3 Semantic validation.** A model validator on `PuzzleSpec` checks for:
      unique variable names, unique non-empty domains, constraint and query variables
      that exist, `value_eq` values that are in the domain, and `sum_eq` only over
      integer domains (negative values allowed, so `k >= 0` goes). *Acceptance:* each
      of the cases in the audit gives a 422 with a message that names the field, and
      none gives a 500.
- [x] ✅ **2.4 Limits on state space and runtime.** Compute ∏|domain| before enumerating
      and reject anything above a configurable limit (default 10⁷). The error suggests
      Monte Carlo or the Phase 4 solver. Cap the work Monte Carlo does per request.
      Cap generator parameters so they can't produce puzzles that can't be solved.
- [x] ✅ **2.5 Property-based tests (Hypothesis).** Generate random puzzles and check that:
      0 ≤ P ≤ 1; P(Q|G) + P(¬Q|G) = 1; the answer doesn't change when variables are
      permuted or when a constraint that is always true is added; uniform weights give
      the same answer as no weights; and P(Q|G)·P(G) = P(Q∧G).
- [x] ✅ **2.6 Exact vs Monte Carlo agreement test.** Run 200 seeded puzzles. The 95%
      Wilson interval should contain the exact answer in at least 90% of them,
      tested statistically and not flaky.
- [x] ✅ **2.7 Golden puzzle suite.** Encode about 30 classic problems whose published
      answers are known: boy–girl variants, Monty Hall, the two-headed coin, sums of
      2d6 and 3d6, Banach matchbox (small n), birthday (small n), and so on. The suite
      is also the puzzle library behind the UI.

## Phase 3: Expressive DSL (0.3.0)

At present the DSL can only express independent variables with count, value and sum
atoms. This phase brings it up to interview-level puzzles.

- [x] ✅ **3.1 Boolean composition.** Add `and`, `or` and `not` nodes, and `!=` as an
      operator.
- [x] ✅ **3.2 More atoms.** `var_cmp` (`d1 > d2`), `in_set`, `all_distinct`, `max`/`min`
      comparisons, `increasing`, and `run` (k consecutive equal values) for streak
      puzzles.
- [x] ✅ **3.3 Draws without replacement.** A `draw` block over a multiset population
      (a deck of cards, an urn), with ordered or unordered draws. *Acceptance:* the
      golden tests for P(two aces in five cards), P(both red | at least one red) from
      an urn, and the classic hand probabilities in poker all pass.
- [x] ✅ **3.4 Hidden and dependent variables.** Weights conditioned on another variable,
      which amounts to a small Bayesian network. *Acceptance:* "pick one of three coins,
      one of them two-headed, flip and see H: P(two-headed)?" and the
      base-rate/disease-test problem both give the right fraction.
- [x] ✅ **3.5 Expectation and distribution queries.** `E[expr]`, `Var[expr]` and the full
      PMF of a random variable, conditional on the constraints. Results are exact
      fractions.
- [x] ✅ **3.6 Text syntax.** A small parser for queries such as
      `P(d1 + d2 == 7 | d1 != d2)` and `E[max(d1, d2)]`, which compiles to the JSON
      DSL, with the JSON still the canonical form. The UI gets a single-line input box.
- [x] ✅ **3.7 DSL versioning.** `schema_version`, a JSON Schema export published with
      the docs, and migrations for older specs.

## Phase 4: Solver performance (0.4.0)

- [x] ✅ **4.1 Benchmark suite.** `benchmarks/` measures states per second for exact
      enumeration and samples per second for Monte Carlo, at several sizes. The README
      publishes a baseline table.
- [x] ✅ **4.2 Generating-function and dynamic-programming solver.** Solve sum and count
      constraints over independent variables by polynomial convolution instead of
      enumeration, in polynomial time. *Acceptance:* P(sum of 100d6 ≥ 400) is solved
      exactly in under 1 s. A Hypothesis test checks it against brute force on every
      small instance.
- [x] ✅ **4.3 Symmetry reduction.** For exchangeable variables, enumerate multinomial
      counts instead of every assignment.
- [x] ✅ **4.4 `auto` solver.** A planner estimates the cost and picks enumeration, the DP
      solver or Monte Carlo. Every response reports which method it used and why.
- [x] ✅ **4.5 Better Monte Carlo.** Add a vectorised NumPy path (optional extra),
      `target_halfwidth` early stopping, and reporting of the effective sample size.
      Use sequential or importance sampling for rare conditions, where rejection
      sampling throws away more than 99% of draws.

## Phase 5: Puzzle generation and CLI (0.5.0)

- [x] ✅ **5.1 Non-triviality filter.** Reject answers of 0 or 1, vacuous conditions
      (given = total) and redundant constraints. *Acceptance:* fewer than 1% of
      generated puzzles are trivial (36% today).
- [x] ✅ **5.2 Difficulty score.** Features include the size of the state space, the
      number and type of constraints, the size of the answer's denominator, and a
      **trap score**: how far the answer is from the naive one you get by ignoring the
      condition. Calibrate it into easy, medium and hard tiers against the golden suite.
- [x] ✅ **5.3 Generator families for Phase 3:** cards, urns, Bayes problems, streaks and
      expected value.
- [x] ✅ **5.4 Natural-language rendering.** Deterministic templates turn a spec into
      text, for example "Two fair coins are flipped. Given that at least one shows
      heads, what is the probability that both do?"
- [x] ✅ **5.5 Canonical form and deduplication.** Normalise variable names and order so
      that batches contain no duplicate puzzles.
- [x] ✅ **5.6 `ppe` CLI.** Commands: `ppe solve puzzle.json [--method auto|exact|mc]`,
      `ppe explain`, `ppe generate --family dice --difficulty hard -n 50 --format
      jsonl|md` and `ppe serve`.

## Phase 6: Explanations and practice mode (0.6.0)

- [x] ✅ **6.1 Structured explanations.** Steps are returned as JSON (variables, sample
      space, conditioning, Bayes' rule, result) and rendered as text, Markdown or
      KaTeX. Explanations from the DP solver show the recurrence.
- [x] ✅ **6.2 Common wrong answer.** When the trap score is high, the explanation names
      the naive answer and says why it's wrong.
- [x] ✅ **6.3 Practice mode in the UI.** The answer is hidden and the user types a
      fraction, which is graded exactly. Hints reveal one explanation step at a time.
      Difficulty adapts to the user's streak, and progress is kept in `localStorage`.
- [x] ✅ **6.4 Accessibility pass.** Meet WCAG 2.1 AA: keyboard flow, contrast in both
      themes, and labels on the probability bar and CI chart.

## Phase 7: Distribution, docs and playground (1.0.0)

- [x] ✅ **7.1 Choose the PyPI name and configure the trusted publisher** (**needs you**).
      `ppe` is probably taken, and `probability-puzzle-engine` is the suggested
      alternative. Set it up on pypi.org with the `release.yml` workflow and the `pypi`
      environment.
- [x] ✅ **7.2 Release workflow.** A tag triggers the build, publishes to PyPI and
      creates a GitHub release with notes from the changelog.
- [x] ✅ **7.3 Browser playground (Pyodide).** The existing UI runs the solver in the
      browser through Pyodide, with no server needed, and is deployed to GitHub Pages
      next to the docs (**needs you**: enable Pages with GitHub Actions as the source).
      Share links open straight into the puzzle.
- [x] ✅ **7.4 Docs site (MkDocs Material).** Sections: getting started, a DSL reference
      with every atom and examples, solver internals (enumeration, generating
      functions, the Wilson interval), a cookbook of the golden puzzles, and an API
      reference built with mkdocstrings. `mkdocs build --strict` runs in CI.
- [x] ✅ **7.5 API contract.** Routes go under `/v1`. Responses use typed Pydantic models
      so they show up in OpenAPI, and errors follow one structured model. Add a request
      size limit and per-request timeouts.
- [x] ✅ **7.6 Container.** A Dockerfile (non-root, slim) and `compose.yaml`, with a
      smoke test in CI.
- [x] ✅ **7.7 README rewrite.** Add badges (CI, PyPI, Python, mypy, license), a GIF of the
      UI, a "Try it in your browser" link, the benchmark table and the golden-puzzle
      results.

## Phase 8: Community and 1.0.0

- [x] ✅ **8.1** Add `CHANGELOG.md` in Keep a Changelog format, filled in back to 0.1.0.
- [x] ✅ **8.2** Add `CONTRIBUTING.md` (with "how to add a constraint atom"),
      `CODE_OF_CONDUCT.md`, `SECURITY.md`, `CITATION.cff`, and issue and PR templates.
- [x] ✅ **8.3 Stability policy.** Document the public API (`ppe.solve`, `ppe.explain`,
      `ppe.generate` and the DSL schema v1) and the semantic-versioning promise.
- [ ] ⬜ **8.4 Release 1.0.0.** Every phase above is done, CI is green on 3.10–3.14, the
      playground is live, and the package is on PyPI.

---

## After 1.0

These were ideas, not commitments. The maintainer can promote any of them into a phase.

- [ ] ⬜ An optional OCaml or Rust core for verified or faster enumeration (this replaces
  the old "OCaml backend" item). Not started: see the note below.
- [x] ✅ Markov chains and absorbing-state puzzles, such as expected flips until HH
  ([docs](docs/markov.md)).
- [x] ✅ Bounded continuous distributions through discretisation
  ([docs](docs/continuous.md)).
- [x] ✅ Puzzle of the day ([docs](docs/daily-and-anki.md)).
  - [ ] ⬜ A shared leaderboard. It needs a server with storage and accounts, which the
    project does not have; the daily streak is kept in the browser instead.
- [x] ✅ Export to Anki decks ([docs](docs/daily-and-anki.md)).

**On a native core.** The exact solvers are already fast where it matters: the planner
routes large puzzles to symmetry reduction or dynamic programming, which beat brute
enumeration by orders of magnitude (see the benchmarks), and Monte Carlo has a NumPy
engine. A Rust or OCaml core would speed up only the remaining brute-force enumeration,
and it would mean compiled wheels for every platform, a second toolchain in CI, and no
pure-Python install or Pyodide playground without a fallback. It is worth doing only if
a real workload is bottlenecked on enumeration.
