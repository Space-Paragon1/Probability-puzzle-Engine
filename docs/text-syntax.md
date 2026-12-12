# Text syntax

Queries can be written as one line of text. The text compiles to the
[JSON DSL](dsl.md), which stays the canonical form: `ppe solve`, the web UI and
`POST /v1/parse` all accept text, and `POST /v1/text` turns any puzzle back into text.

```text
P(event)                 probability
P(event | condition)     conditional probability
E[expr]  E[expr | condition]
Var[expr | condition]
Dist[expr | condition]   the full distribution (PMF[...] is a synonym)
```

Several conditions can be separated by commas; they are combined with *and*.

## Events

| Form | Meaning |
|---|---|
| `x == v`, `x != v` | a variable equals (or not) a value |
| `x in {a, b}` | a variable takes one of several values |
| `x < y` (any of `== != < <= > >=`) | compares two variables or expressions |
| `a and b`, `a or b`, `not a` | also `&&`, `\|\|`, `!`; parentheses group |
| `true`, `false` | constants |
| `all_distinct(x1..x5)` | no two variables equal |
| `increasing(...)`, `nondecreasing(...)` | strictly or weakly increasing order |
| `run(k, vars)` | some value repeats in `k` consecutive variables |
| `run(k, vars == v)`, `run(k, vars in {..})` | a run of `k` consecutive `v`s |
| `multiplicities(vars) == [3, 2]` | value counts, largest first (here, a full house) |

## Expressions

| Form | Meaning |
|---|---|
| `d1 + d2`, `d1 - d2`, `2 * d1` | arithmetic on numeric variables and integers |
| `sum(d1..d5)` | sum of variables |
| `count(c1..c5 == H)`, `count(d1..d3 in {5, 6})` | how many variables take the value(s) |
| `max(d1, d2)`, `min(d1..d3)` | maximum and minimum (lists and ranges mix) |
| `abs(d1 - d2)` | absolute value |
| `I(event)` | indicator: 1 when the event holds, else 0 |

`d1..d5` is a range of variables: `d1, d2, d3, d4, d5`. Values are bare words
(`H`, `red`) or numbers; quote them (`'H'`, `"two words"`) when they are not plain
identifiers. A name that is neither a variable nor a value of any variable is an error,
so typos such as `P(c3 == H)` with two coins are caught.

## Examples

Each row is checked by the test suite.

| Query | Variables | Answer |
|---|---|---|
| `P(c1 == H \| c2 == T)` | 3 coins | 1/2 |
| `P(count(c1..c3 == H) >= 2)` | 3 coins | 1/2 |
| `P(not c1 == H \|\| c2 != c3)` | 3 coins | 3/4 |
| `P(c1 == 'H' and c2 == "T")` | 2 coins | 1/4 |
| `P(run(3, c1..c5 == H))` | 5 coins | 1/4 |
| `P(run(2, c1..c5))` | 5 coins | 15/16 |
| `E[count(c1..c4 == H) \| c1 == H]` | 4 coins | 5/2 |
| `P(d1 + d2 == 7)` | 2 dice | 1/6 |
| `P(sum(d1..d3) >= 10)` | 3 dice | 5/8 |
| `P(max(d1, d2) == 6)` | 2 dice | 11/36 |
| `P(min(d1..d3) > 2)` | 3 dice | 8/27 |
| `P(d1 > d2)` | 2 dice | 5/12 |
| `P(abs(d1 - d2) <= 1)` | 2 dice | 4/9 |
| `P(2 * d1 > d2 + 3)` | 2 dice | 1/2 |
| `P(all_distinct(d1..d3))` | 3 dice | 5/9 |
| `P(increasing(d1..d3))` | 3 dice | 5/54 |
| `P(nondecreasing(d1..d3))` | 3 dice | 7/27 |
| `P(multiplicities(d1..d4) == [2, 2])` | 4 dice | 5/72 |
| `P(count(d1..d3 in {5, 6}) == 2)` | 3 dice | 2/9 |
| `E[d1 + d2]` | 2 dice | 7 |
| `E[I(d1 == 6) + I(d2 == 6)]` | 2 dice | 1/3 |
| `Var[sum(d1..d2)]` | 2 dice | 35/6 |

## Errors

Errors point at the problem:

```console
$ ppe solve --coins 2 "P(c1 == )"
ppe: error: bad query: expected a number, a name or '(' at position 8
  P(c1 == )
          ^
```
