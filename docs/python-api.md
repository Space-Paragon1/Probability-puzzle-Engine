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

## Generation

::: ppe.generate.generate

::: ppe.generate.generate_batch

::: ppe.generate.GeneratedPuzzle
    options:
      members: [answer, to_dict]
