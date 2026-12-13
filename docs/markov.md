# Markov chains

Some puzzles run until something happens: flip until two heads in a row, walk until you
hit an edge, play until one player is ruined. These are *absorbing Markov chains*, and
the engine solves them exactly, with fractions, from the first-step equations.

There are two ways to describe one.

## Waiting for a pattern

Draw symbols (a fair coin by default) until one of the patterns appears as consecutive
draws. You get the expected number of draws, and the probability that each pattern comes
first. With two or more patterns this is [Penney's game](https://en.wikipedia.org/wiki/Penney%27s_game).

```console
$ ppe markov --pattern HTH --pattern HHT
Expected steps: 6
P(HHT first) = 2/3 ≈ 0.666667
P(HTH first) = 1/3 ≈ 0.333333
```

```json
{"kind": "patterns", "patterns": ["HTH", "HHT"]}
```

`alphabet` sets the symbols and their weights (`{"H": 1, "T": 1}` by default); each symbol
is one character. `ppe markov --die 6 --pattern 66` uses the faces of a die. A pattern
may not contain another one, since the shorter would always appear first.

| Patterns | Alphabet | Expected draws | First |
|---|---|---|---|
| `HH` | coin | 6 | `HH`: 1 |
| `HT` | coin | 4 | `HT`: 1 |
| `HTH` | coin | 10 | `HTH`: 1 |
| `HHH` | coin | 14 | `HHH`: 1 |
| `HHT, HTH` | coin | 6 | `HHT`: 2/3 |
| `THH, HHH` | coin | 7 | `THH`: 7/8 |
| `HH, TH` | coin | 3 | `TH`: 3/4 |
| `66` | die | 42 | `66`: 1 |

## Any chain

Give the transition weights out of each state and a start state. A state with no way
out (no transitions, or only a self-loop) is absorbing. Weights are normalised per state
and may be fractions such as `"1/3"`.

Gambler's ruin, starting with 1 and stopping at 0 or 4:

```json
{
  "kind": "chain",
  "start": "1",
  "transitions": {
    "1": {"0": 1, "2": 1},
    "2": {"1": 1, "3": 1},
    "3": {"2": 1, "4": 1}
  }
}
```

```console
$ ppe markov ruin.json
Expected steps: 3
P(end in 0) = 3/4
P(end in 4) = 1/4

First-step equations (E[s] = expected steps left from state s):
  E[1] = 1 + 1/2·E[2]
  E[2] = 1 + 1/2·E[1] + 1/2·E[3]
  E[3] = 1 + 1/2·E[2]
```

The answer reports `expected_steps`, `absorption` (the probability of ending in each
absorbing state that can be reached), the transient states, and the first-step
equations behind the expected value. A chain that can get stuck where it never reaches
an absorbing state is rejected, because its expected time is infinite.

## How it is solved

For transient states the expected number of steps `E[s]` satisfies
`E[s] = 1 + Σ P(s→t)·E[t]`, and the probability of ending in absorbing state `a` satisfies
`h[s] = P(s→a) + Σ P(s→t)·h[t]`. The engine solves both together by Gauss–Jordan
elimination over exact fractions. A pattern puzzle is first compiled into a chain whose
states are the longest pattern prefix seen so far, the same idea as the Aho–Corasick
automaton. Chains are limited to 2,000 states.

Use it from Python with `ppe.solve_markov`, over HTTP with `POST /v1/markov`, or in the
web UI's *Chains & continuous* tab:

![Penney's game in the web UI: HHT beats HTH with probability 2/3, with the first-step equations](images/ui-chains.png)
