# Getting started

## Install

```console
pip install probability-puzzle-engine          # the solver, CLI and server
pip install "probability-puzzle-engine[fast]"  # adds NumPy: faster Monte Carlo, and continuous puzzles
```

Python 3.10 or newer is required. Until the package is on PyPI, install from a clone
with `pip install -e ".[dev]"`.

## From the command line

```console
$ ppe solve --coins 2 "P(c1 == H and c2 == H | c1 == H or c2 == H)"
P = 1/3 ≈ 0.333333

$ ppe solve --dice 3 "E[max(d1..d3)]"
E = 119/24 ≈ 4.95833

$ ppe explain --dice 2 "P(d1 + d2 == 7 | d1 != d2)" --format md
$ ppe generate --family cards --difficulty hard -n 5 --format md
$ ppe library                 # the golden puzzles
$ ppe serve                   # web UI on http://127.0.0.1:8000
```

See [Command line](cli.md) for every option.

## From Python

```python
from ppe import parse, solve, explain

spec = parse("P(d1 + d2 == 7 | d1 != d2)", dice=2)
result = solve(spec)
result.fraction        # Fraction(1, 5)
result.method          # 'enumeration'
print(explain(spec).to_markdown())
```

`parse` builds a puzzle from text plus quick variables (`coins=`, `dice=`, `sides=`) or
explicit `variables=` and `draws=`. You can also write the JSON form directly and pass a
`dict` or a [`PuzzleSpec`](dsl.md):

```python
solve({
    "variables": [
        {"name": "sick", "domain": ["yes", "no"], "weights": ["1/1000", "999/1000"]},
        {"name": "test", "domain": ["pos", "neg"], "parents": ["sick"],
         "cpt": {"yes": ["99/100", "1/100"], "no": ["5/100", "95/100"]}},
    ],
    "constraints": [{"type": "value_eq", "var": "test", "value": "pos"}],
    "query": {"type": "value_eq", "var": "sick", "value": "yes"},
}).fraction            # Fraction(11, 566)
```

## The web UI

`ppe serve` starts the REST API and the web UI. The UI has three views:

- **Solve**: edit variables and draws, type a query, and compare exact and Monte Carlo
  answers. Explanations are shown step by step, and share links reopen the puzzle.
- **Practice**: generated puzzles at adaptive difficulty. Type an exact answer, take
  hints one step at a time, and keep your streak in the browser.
- **Library**: the golden puzzles, ready to open or practise.

The same UI runs without a server in the [playground](playground.md).

## With Docker

```console
docker compose up        # http://localhost:8000
```
