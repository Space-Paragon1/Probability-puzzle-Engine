# Continuous distributions

Questions about continuous variables, such as "two numbers are picked uniformly from 0
to 1; what is the chance their sum is below 1?", have no finite sample space to count.
The engine answers them *numerically*, with an error estimate, by discretisation.

```console
$ ppe continuous "P(x + y < 1)" --var x=uniform:0:1 --var y=uniform:0:1
P(x + y < 1) ≈ 0.499759 (± 3.6e-04)
2000 bins per variable, 4,000,000 grid points
```

Unlike every other answer in the engine, these are approximations, not exact fractions.
They need NumPy: install with `pip install "probability-puzzle-engine[fast]"`.

## Distributions

Every distribution is bounded, so its range can be cut into bins.

| `dist` | Parameters | `--var` form |
|---|---|---|
| `uniform` | `low` (0), `high` (1) | `x=uniform:0:1` |
| `triangular` | `low` (0), `mode` (0.5), `high` (1) | `x=triangular:0:0.5:1` |
| `normal` | `mean` (0), `sd` (1), `low`, `high` (default mean ± 6 sd) | `x=normal:0:1` |
| `exponential` | `rate` (1), `high` (default 30 / rate) | `x=exponential:2` |
| `beta` | `a` (2), `b` (2) | `x=beta:2:3` |

Truncated distributions are renormalised to their range, so `normal` with `low: 0` is a
half-normal.

## Queries

`P(event)` or `E(expression)`, each with an optional `| condition`:

```text
P(x + y < 1)
P(max(x, y) > 0.5 | x < 0.8)
E(x * y)
E(abs(x - y) | x + y < 1)
P(x < y < z)
```

Expressions use numbers, variable names, `+ - * / **`, comparisons (chained comparisons
such as `x < y < z` work), `and`, `or`, `not`, and the functions `abs`, `min`, `max`,
`sqrt`, `exp` and `log`. The query is parsed into a syntax tree and checked against this
list; it is never passed to Python's `eval`.

| Variables | Query | Exact | Engine |
|---|---|---|---|
| x, y ~ U(0, 1) | `P(x + y < 1)` | 1/2 | 0.4998 |
| x, y ~ U(0, 1) | `E(max(x, y))` | 2/3 | 0.666667 |
| x, y ~ U(0, 1) | `P(x**2 + y**2 < 1)` | π/4 ≈ 0.785398 | 0.7854 |
| x, y ~ U(0, 1) | `P(x > 0.5 \| x + y < 1)` | 1/4 | 0.2499 |
| x, y, z ~ U(0, 1) | `P(x < y < z)` | 1/6 ≈ 0.166667 | 0.1635 |
| x ~ N(0, 1) | `P(x < 1)` | 0.841345 | 0.84133 |
| x ~ Beta(2, 3) | `E(x)` | 2/5 | 0.4 |

## How it is solved

1. Each variable's range is cut into `n` equal bins. A bin gets its exact probability
   mass from the distribution's CDF and stands at its midpoint.
2. The query is evaluated on the product grid with NumPy (the `fast` extra), once with
   `n/2` bins per variable and once with `n`.
3. For a smooth expectation the midpoint rule's error falls like `1/n²`, so one step of
   Richardson extrapolation removes the leading term. For a probability, or anything with
   a comparison, the boundary cuts through bins and the error swings with where it falls,
   so the fine-grid answer is reported and twice the change between the two grids is the
   error estimate.

`n` defaults to the most bins that fit four million grid points: 65,536 for one
variable, 2,000 for two, 158 for three. More variables mean a coarser grid, so the
error grows; up to six variables are allowed. Set `bins` (or `--bins`) to choose `n`.

The error estimate is a guide, not a guarantee. A query with a very thin region, such as
`P(abs(x - y) < 0.0001)`, needs bins narrower than that region.

Use it from Python with `ppe.solve_continuous`, over HTTP with `POST /v1/continuous`, or
in the web UI's *Chains & continuous* tab:

![A continuous query in the web UI: P(x + y < 1 | x > 0.25) ≈ 0.374761 ± 0.0004](images/ui-continuous.png)
