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

## `ppe markov`

Absorbing Markov chains and waiting-for-a-pattern puzzles, solved exactly (see
[Markov chains](markov.md)). Give a chain or pattern puzzle as a JSON file, or patterns
with `--pattern` (repeatable). `--alphabet HT` sets equally likely symbols, `--die 6` uses
the faces of a die, and `--json` prints the full result.

## `ppe continuous`

A query over bounded continuous distributions, estimated on a grid (see
[Continuous distributions](continuous.md)): `ppe continuous "P(x + y < 1)" --var
x=uniform:0:1 --var y=uniform:0:1`. `--bins` sets the bins per variable; a JSON file
works in place of the query.

## `ppe daily`

The puzzle of the day (see [Puzzle of the day and Anki](daily-and-anki.md)). `--date
YYYY-MM-DD` picks another day, `--answer` shows the answer, `--json` prints everything.

## `ppe anki`

Writes an Anki import file: `-n` cards (default 20) from `--family` and `--difficulty`,
or the golden puzzles with `--library`. `-o` writes to a file, `--deck` names the deck.

## `ppe serve`

Runs the web UI and REST API with uvicorn: `--host` (default `127.0.0.1`), `--port`
(default 8000), `--reload`.
