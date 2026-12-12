# JSON DSL reference

A puzzle is a JSON object. Its JSON Schema is served at `GET /v1/schema` and published
as [schema.json](schema.json).

```json
{
  "schema_version": 1,
  "variables": [{"name": "c1", "domain": ["H", "T"]}, {"name": "c2", "domain": ["H", "T"]}],
  "draws": [],
  "constraints": [{"type": "count_eq", "vars": ["c1", "c2"], "values": ["H"], "op": ">=", "k": 1}],
  "query": {"type": "count_eq", "vars": ["c1", "c2"], "values": ["H"], "op": "==", "k": 2}
}
```

The answer is `P(query | all constraints)` for an event query, or the expectation,
variance or distribution of an expression under the constraints.

| Field | Type | Notes |
|---|---|---|
| `schema_version` | `1` | Optional. Older specs without it, or with `"1"`, are migrated. |
| `variables` | list of [variables](#variables) | |
| `draws` | list of [draws](#draws) | Default `[]`. |
| `constraints` | list of [events](#events) | Default `[]`. All must hold. |
| `query` | an [event](#events) or a [value query](#value-queries) | |

Names must be unique across variables and the variables that draws create. A semantic
check runs after parsing, and its errors give the path of the problem, for example
`constraints[1].var: unknown variable 'zz'`.

## Variables

```json
{"name": "d1", "domain": ["1", "2", "3", "4", "5", "6"]}
{"name": "coin", "domain": ["H", "T"], "weights": ["2/3", "1/3"]}
{"name": "test", "domain": ["pos", "neg"], "parents": ["sick"],
 "cpt": {"yes": ["99/100", "1/100"], "no": ["5/100", "95/100"]}}
```

- `domain`: the values, as strings. When every value is an integer the variable is
  **numeric** and can be summed, compared and ordered.
- `weights` (optional): one weight per value: integers, floats or fraction strings such
  as `"1/3"`. They are normalised, and floats are converted exactly. With no weights,
  values are equally likely.
- `parents` and `cpt` (optional): a conditional probability table. `cpt` maps each
  combination of parent values, joined with commas (`"H,T"` for two parents), to one
  weight list. Parents must be declared earlier.

## Draws

```json
{"name": "card", "population": {"heart": 13, "other": 39}, "n": 2}
```

Draws `n` items (at most 64) without replacement from `population` and creates the
variables `card1`…`cardn`. With `"ordered": false` the draw is a hand: the puzzle may only
refer to all of its variables together and symmetrically (counts, sums, `max`,
`all_distinct`, `multiplicities`), which lets the solver count multisets instead of
sequences.

## Events

Every event has a `type`. `op` is one of `==`, `!=`, `>=`, `<=`, `>`, `<`.

| `type` | Fields | Holds when |
|---|---|---|
| `value_eq` | `var`, `value` | the variable equals the value |
| `in_set` | `var`, `values` | the variable is one of the values |
| `count_eq` | `vars`, `values`, `op`, `k` | (number of `vars` whose value is in `values`) `op` `k` |
| `sum_eq` | `vars`, `op`, `k` | (sum of numeric `vars`) `op` `k` |
| `max_cmp`, `min_cmp` | `vars`, `op`, `k` | (max or min of `vars`) `op` `k` |
| `var_cmp` | `left`, `op`, `right` | two variables compare (numerically when both are numeric) |
| `compare` | `left`, `op`, `right` | two [expressions](#expressions) compare |
| `all_distinct` | `vars` | no two equal |
| `increasing` | `vars`, `strict` (default `true`) | values increase in order |
| `run` | `vars`, `length`, `values` (optional) | some value (from `values`, if given) fills `length` consecutive variables |
| `multiplicities` | `vars`, `pattern` | sorted value counts equal `pattern`, e.g. `[3, 2]` |
| `and`, `or` | `args` | all / any of the events |
| `not` | `arg` | the event does not hold |

## Expressions

| `type` | Fields | Value |
|---|---|---|
| `const` | `value` | an integer or a string |
| `var` | `name` | the variable's value |
| `sum` | `vars` | sum of the variables |
| `count` | `vars`, `values` | how many variables take one of the values |
| `max`, `min` | `args` | max or min of the expressions |
| `add`, `mul` | `args` | sum or product |
| `sub` | `left`, `right` | difference |
| `abs` | `arg` | absolute value |
| `indicator` | `event` | 1 if the event holds, else 0 |

Arithmetic needs numeric operands. Comparing a text value with a number is allowed only
for equality.

## Value queries

```json
{"type": "expectation", "expr": {"type": "max", "args": [{"type": "var", "name": "d1"}, {"type": "var", "name": "d2"}]}}
```

| `type` | Result |
|---|---|
| `expectation` | E[expr \| constraints] as an exact fraction |
| `variance` | Var[expr \| constraints] |
| `distribution` | every value of expr with its exact probability; the expression may be symbolic (a coin's face, say) |

## Results

An exact result has `status` `"ok"`, or `"undefined_condition"` when the constraints
have probability 0, in which case no answer is given. Counts (`total`, `given`, `hit`)
count states with positive probability. For weighted puzzles the answer comes from the
probability mass, not from the counts.
