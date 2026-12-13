# Python API

Everything below is importable from the top-level package (`from ppe import solve`).

## Solving

::: ppe.solve.solve

::: ppe.solve.explain

::: ppe.solve.parse

::: ppe.core.exact.solve_exact

::: ppe.core.monte_carlo.solve_monte_carlo

## Results

::: ppe.core.result.ExactSolveResult
    options:
      members: false

::: ppe.core.monte_carlo.MonteCarloResult
    options:
      members: false

::: ppe.core.result.SolverError

::: ppe.core.explanation.Explanation

## Puzzles

::: ppe.dsl.schema.PuzzleSpec
    options:
      members: [all_variables, query_kind, state_space_size]

::: ppe.dsl.text.parse_query

::: ppe.dsl.text.to_text

## Markov chains and continuous distributions

::: ppe.markov.solve_markov

::: ppe.markov.PatternSpec
    options:
      members: false

::: ppe.markov.ChainSpec
    options:
      members: false

::: ppe.markov.MarkovResult

::: ppe.continuous.solve_continuous

::: ppe.continuous.ContinuousSpec
    options:
      members: false

::: ppe.continuous.ContinuousResult

## Puzzle of the day and Anki

::: ppe.daily.daily_puzzle

::: ppe.export.anki_deck

## Generation

::: ppe.generate.generate

::: ppe.generate.generate_batch

::: ppe.generate.GeneratedPuzzle
    options:
      members: [answer, to_dict]
