# Probability Puzzle Engine

[![CI](https://github.com/Space-Paragon1/Probability-puzzle-Engine/actions/workflows/ci.yml/badge.svg)](https://github.com/Space-Paragon1/Probability-puzzle-Engine/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/probability-puzzle-engine)](https://pypi.org/project/probability-puzzle-engine/)
[![Python](https://img.shields.io/badge/python-3.10%E2%80%933.14-blue)](pyproject.toml)
[![mypy: strict](https://img.shields.io/badge/mypy-strict-2a6db2)](https://mypy.readthedocs.io/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**[▶ Live playground](https://space-paragon1.github.io/Probability-puzzle-Engine/playground/)** ·
**[Documentation](https://space-paragon1.github.io/Probability-puzzle-Engine/)** ·
**[PyPI package](https://pypi.org/project/probability-puzzle-engine/)**

Solve, explain and generate discrete probability puzzles with **exact** answers.

```console
$ ppe solve --dice 2 "P(d1 + d2 == 7 | d1 != d2)"
P(d1 + d2 == 7 | d1 != d2)
P = 1/5 ≈ 0.2
method: enumeration (the state space is small (36 states), so every state is enumerated)
```

![A tour of the web UI: solving, distributions, exact versus Monte Carlo, the library, practice mode, Markov chains and continuous distributions](docs/images/ui-tour.gif)

**[Try it in your browser](https://space-paragon1.github.io/Probability-puzzle-Engine/playground/)**
(no install; Python runs in the page) · **[Documentation](https://space-paragon1.github.io/Probability-puzzle-Engine/)**

## Features

- **Exact answers.** Fractions, not floats, from integer arithmetic throughout.
  P(sum of 100d6 ≥ 400) is a 78-digit fraction, computed in about 60 ms.
- **An expressive puzzle language**, as one line of text or as JSON: fair, weighted and
  conditional variables (Bayes nets), draws without replacement, sums, counts, max/min,
  arithmetic, runs, poker-style multiplicity patterns, and probability, expectation,
  variance and distribution queries.
- **Solvers that scale.** A planner chooses between enumeration, symmetry reduction
  over exchangeable variables, and dynamic programming over sufficient statistics, and
  tells you which it used and why. When nothing exact fits, it falls back to Monte Carlo
  with likelihood weighting, honest confidence intervals and an optional vectorised NumPy
  engine.
- **Explanations.** Step by step, with Bayes' rule written out in LaTeX and the common
  wrong answer called out when there is a trap.
- **Puzzle generation.** Seven families (coins, dice, cards, urns, Bayes, streaks,
  expected value), filtered for non-trivial puzzles, scored for difficulty, rendered as
  English questions and deduplicated.
- **Practice mode.** Answers are graded exactly, hints come one step at a time, and the
  difficulty adapts to your streak.
- **Beyond finite puzzles.** Markov chains and pattern waiting times solved exactly
  (expected flips until HH is 6), and continuous distributions estimated with an error
  bound (P(x + y < 1) for two uniforms ≈ 0.4998 ± 0.0004).
- **A puzzle of the day and Anki decks.** One shared puzzle per date with a daily
  streak, and any set of puzzles exported as flash cards with full explanations.
- **Everywhere.** Python API, `ppe` command line, REST API with an accessible web UI,
  Docker image, and an in-browser playground.

## Install

```console
pip install probability-puzzle-engine            # or: pip install -e ".[dev]" from a clone
pip install "probability-puzzle-engine[fast]"    # adds NumPy: faster Monte Carlo, and continuous puzzles
```

## Use it

```console
ppe solve --coins 2 "P(c1 == H and c2 == H | c1 == H or c2 == H)"   # 1/3
ppe solve --dice 3 "E[max(d1..d3)]"                                  # 119/24
ppe solve --dice 2 "Dist[d1 + d2]"
ppe explain examples/two_coins.json --format md
ppe generate --family cards --difficulty hard -n 10 --format md
ppe library monty-hall | ppe solve -
ppe markov --pattern HTH --pattern HHT     # Penney's game: HHT wins 2/3
ppe continuous "E(max(x, y))" --var x=uniform --var y=uniform       # ≈ 0.666667
ppe daily                                    # today's puzzle
ppe anki -n 50 -o deck.txt                   # flash cards for Anki
ppe serve                                    # web UI and API on http://127.0.0.1:8000
docker compose up                            # the same, in a container
```

```python
from ppe import parse, solve, explain

spec = parse("P(all_distinct(d1..d3) | max(d1..d3) == 6)", dice=3)
solve(spec).fraction                # Fraction(60, 91)
print(explain(spec).to_markdown())  # the steps
```

The [text syntax](docs/text-syntax.md), the [JSON DSL](docs/dsl.md), the
[REST API](docs/rest-api.md), the [solvers](docs/solvers.md), [Markov chains](docs/markov.md),
[continuous distributions](docs/continuous.md) and the
[puzzle of the day and Anki export](docs/daily-and-anki.md) are documented in `docs/`.

## Golden puzzles

35 classic puzzles with published answers ship with the package. The engine reproduces
every one exactly, with every solver that applies, on every commit. A selection:

| Puzzle | Query | Answer |
|---|---|---|
| A boy born on a Tuesday | `P(s1 == B and s2 == B \| (s1 == B and day1 == Tue) or (s2 == B and day2 == Tue))` | 13/27 |
| Monty Hall | `P(car == 2 \| host == 3)` | 2/3 |
| Base rate: the rare disease | `P(sick == yes \| test == pos)` | 11/566 |
| Bertrand's box | `P(box == GG \| coin == G)` | 2/3 |
| De Méré: a double six in 24 rolls | `P(count(r1..r24 == 66) >= 1)` | 11033126465283976852912127963392284191/22452257707354557240087211123792674816 |
| Expected maximum of two dice | `E[max(d1, d2)]` | 161/36 |
| Three heads in a row | `P(run(3, c1..c10 == H))` | 65/128 |
| Banach's matchbox problem (n = 3) | `P((count(p1..p4 == L) == 3 and p5 == L) or (count(p1..p4 == R) == 3 and p5 == R))` | 1/4 |
| Birthday problem (months) | `P(all_distinct(m1..m4))` | 55/96 |
| Poker: full house | `P(multiplicities(c1..c5) == [3, 2])` | 6/4165 |

All of them are in the [cookbook](https://space-paragon1.github.io/Probability-puzzle-Engine/cookbook/),
in `ppe library`, and in the web UI's Library view.

## Benchmarks

Exact throughput counts every state of the full space, so the DP and symmetry solvers
show how many assignments they account for without visiting them. From
`python -m benchmarks.run` on a cloud container ([full table](benchmarks/BASELINE.md)):

| Group | Case | Method | States / samples | Time | Throughput | Answer |
|---|---|---|---:|---:|---:|---:|
| enumeration | 18 coins | enumeration | 262,144 | 199.2 ms | 1.3M states/s | 0.685471 |
| symmetry | 16 dice, count of sixes | symmetry | 2,821,109,907,456 | 284.3 ms | 9.9T states/s | 0.774009 |
| dp | 100d6 sum | dp | 6.53 × 10^77 | 54.3 ms | 1.20 × 10^79 states/s | 0.00182302 |
| dp | 300d6 sum | dp | 2.79 × 10^233 | 591.9 ms | 4.71 × 10^233 states/s | 1.94058e-07 |
| cards | poker: full house | symmetry | 371,293 | 61.2 ms | 6.1M states/s | 0.00144058 |
| monte carlo | poker-flush (rejection) | python | 200,000 | 5,270.1 ms | 38.0k samples/s | 0.002035 |
| monte carlo | poker-flush (rejection) | numpy | 200,000 | 154.6 ms | 1.3M samples/s | 0.002075 |

## Development

```console
make install     # editable install with dev extras
make check       # ruff, strict mypy, tests with ≥ 90% branch coverage
make test-e2e    # browser tests (Playwright)
make docs        # documentation site
make bench       # benchmarks
```

See [CONTRIBUTING.md](CONTRIBUTING.md), the [roadmap](ROADMAP.md) and the
[changelog](CHANGELOG.md).

## License

[MIT](LICENSE)
