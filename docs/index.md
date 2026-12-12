# Probability Puzzle Engine

Solve, explain and generate discrete probability puzzles, with **exact** answers.

```console
$ ppe solve --dice 2 "P(d1 + d2 == 7 | d1 != d2)"
P(d1 + d2 == 7 | d1 != d2)
P = 1/5 ≈ 0.2
method: enumeration (the state space is small (36 states), so every state is enumerated)
```

- **Exact arithmetic.** Answers are fractions, not floats: P(sum of 100d6 ≥ 400) comes
  back as a 78-digit fraction in about 60 ms.
- **A real puzzle language.** Coins, dice, weighted and conditional variables, draws
  without replacement, sums, counts, max/min, runs, poker-style multiplicity patterns,
  expectations, variances and full distributions. Write queries as text
  (`P(d1 + d2 == 7 | d1 != d2)`) or as JSON.
- **Solvers that scale.** A planner picks between enumeration, symmetry reduction and
  dynamic programming over sufficient statistics, and falls back to Monte Carlo with
  honest confidence intervals when nothing exact fits.
- **Explanations.** Every exact answer comes with steps: the sample space, the
  condition, Bayes' rule with the numbers filled in, and the common wrong answer when
  there is one.
- **Generation and practice.** Seven families of generated puzzles, scored for
  difficulty, rendered as English questions, and a practice mode that grades your
  answer exactly.
- **Everywhere.** Python API, `ppe` command line, REST API with a web UI, and a
  [playground](playground.md) that runs entirely in your browser.

Every puzzle in the [cookbook](cookbook.md) reproduces its published answer exactly, with
every solver that applies; the test suite checks this on each commit.

Start with [Getting started](getting-started.md).
