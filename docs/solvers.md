# Solvers

`solve(spec)` (and `method=auto` everywhere else) asks a **planner** to estimate the cost
of each exact method, picks the cheapest that fits under the state limit, and reports
which one it used and why:

```console
$ ppe solve --dice 100 "P(sum(d1..d100) >= 400)"
P ≈ 0.00182302, exactly a fraction with a 75-digit numerator and a 78-digit denominator (see --json)
method: dp (the events depend on 1 statistic(s) with at most 501 joint values, so the variables are folded one at a time (≈300,600 steps instead of 6.53 × 10^77 states))
```

The limit is 10,000,000 steps by default; set `PPE_MAX_STATES` or pass `max_states=` to
change it. When nothing exact fits, `auto` falls back to Monte Carlo for probability and
expectation queries. `method="exact"` never samples and fails instead.

## Exact arithmetic

All exact solvers work with integers. Each variable's weights are scaled to a common
denominator, so the weight of a state is an integer product and the answer is a ratio
of two integer sums, reduced at the end. Answers are `fractions.Fraction` objects with no
rounding anywhere.

## Enumeration

Visits every state with positive probability. Independent variables are enumerated with
`itertools.product`. Dependent variables (conditional tables and draws without
replacement) are enumerated depth first, each one conditioned on the variables before
it. Small puzzles (fewer than 100,000 states) always use enumeration: it is the
reference that the other methods are tested against.

## Symmetry reduction

Variables are **exchangeable** when swapping them changes neither their distribution
nor any constraint or query. The planner finds the classes of exchangeable variables
by partition refinement over the puzzle's expressions. Instead of every assignment, it
enumerates the multiset of values in each class, weighted by the multinomial
coefficient (or by the multivariate hypergeometric probability for draws without
replacement):

$$
P(\text{counts } k_1, \dots, k_m) = \frac{n!}{k_1! \cdots k_m!} \prod_i p_i^{k_i}
$$

Sixteen dice asking about the number of sixes have 2.8 × 10¹² assignments but only
20,349 multisets.

## Dynamic programming over sufficient statistics

When every constraint and the query depend on the variables only through a few
**statistics** (sums, counts, maxima, minima) and the variables are independent,
the solver folds the variables in one at a time and keeps a table that maps each joint
value of the statistics to its probability mass. This is the generating-function method:
for a sum it is repeated polynomial multiplication,

$$
G_{S_n}(x) = \prod_{i=1}^{n} \Big( \sum_{v} p_i(v)\, x^{v} \Big),
$$

and the cost is (number of variables) × (table size) × (domain size), polynomial instead
of exponential. Its explanations show the recurrence.

## Monte Carlo

States are sampled ancestrally: each variable is drawn from its distribution given the
earlier ones, so conditional tables and draws without replacement are respected.

- **Rejection sampling** keeps the samples that satisfy the constraints.
- **Likelihood weighting** is used when constraints pin variables to values
  (`value_eq` or `in_set` at the top level). Those variables are drawn only from the
  allowed values, and each sample is weighted by the probability of that choice. No
  samples are thrown away for rare evidence, which matters for problems like a positive
  test for a rare disease.

Probabilities from unweighted samples get a **Wilson score interval**,

$$
\frac{\hat p + \frac{z^2}{2n} \pm z \sqrt{\frac{\hat p (1 - \hat p)}{n} + \frac{z^2}{4n^2}}}{1 + \frac{z^2}{n}},
$$

which behaves well near 0 and 1. Weighted estimates (the ratio Σwt / Σw) and
expectations use the delta-method variance
Σ w²(t − m)² / (Σw)². The result reports the **effective sample size** (Σw)² / Σw²,
the acceptance rate, and warnings when fewer than 1% of samples are accepted.

`target_halfwidth` stops sampling once the interval is narrow enough, and
`max_seconds` caps the time. With NumPy installed (`pip install
"probability-puzzle-engine[fast]"`), runs of 20,000 or more samples are vectorised and
are 15–50 times faster; `engine="python"` or `"numpy"` forces a choice.
