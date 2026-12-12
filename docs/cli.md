# Command line

`pip install probability-puzzle-engine` installs the `ppe` command (`python -m ppe` works
too). Exit status: 0 on success, 1 when the puzzle cannot be solved, 2 for bad input.

## `ppe solve`

```console
ppe solve PUZZLE.json                    # a JSON puzzle
ppe solve - < puzzle.json                # from standard input
ppe solve --dice 2 "P(d1 + d2 == 7)"     # a text query with quick variables
ppe solve PUZZLE.json -q "P(c1 == H)"    # keep the variables, replace the question
```

| Option | Meaning |
|---|---|
| `--coins N`, `--dice N`, `--sides S` | variables `c1..cN` (fair coins) and `d1..dN` (fair dice) for a text query |
| `-q`, `--query TEXT` | the query in text syntax |
| `-m`, `--method` | `auto` (default), `exact`, `enumeration`, `symmetry`, `dp`, `monte_carlo` (or `mc`) |
| `--samples N`, `--seed N`, `--confidence C` | Monte Carlo settings |
| `--max-states N` | the exact solvers' step limit |
| `--json` | print the full result in the REST API's format |

## `ppe explain`

Solves exactly and prints the steps. `--format text` (default), `md` or `json`.

## `ppe generate`

```console
ppe generate --family cards --difficulty hard -n 20 --seed 1 --format md > quiz.md
```

`--family` is one of the [families](generation.md#families) or `any`.
`--format`: `text` (default), `md` (answers in collapsed blocks, ready to share),
`jsonl` or `json`.

## `ppe library`

Lists the golden puzzles with their answers. `ppe library monty-hall` prints one as JSON,
ready for `ppe solve -`, and `--json` prints them all.

## `ppe serve`

Runs the web UI and REST API with uvicorn: `--host` (default `127.0.0.1`), `--port`
(default 8000), `--reload`.
