# Puzzle generation

```python
from ppe import generate, generate_batch

p = generate("bayes", difficulty="hard", seed=7)
p.question    # an English question
p.text        # the same puzzle in text syntax
p.answer      # exact answer, e.g. "11/566"
p.difficulty  # score, tier, trap score and features

batch = list(generate_batch("any", 50, seed=1))   # 50 distinct puzzles
```

From the command line: `ppe generate --family dice --difficulty hard -n 50 --format jsonl`.
Over HTTP: `GET /v1/generate/{family}?difficulty=hard&seed=7`.

## Families

| Family | Puzzles |
|---|---|
| `coins` | fair and biased coins: counts, specific coins, conditions on other coins |
| `dice` | sums, maxima and minima, comparisons, distinct faces, dice with any number of sides |
| `cards` | draws without replacement from a deck: suits, ranks, hands |
| `urns` | coloured balls drawn without replacement |
| `bayes` | a hidden cause, a noisy test and Bayes' rule (conditional tables) |
| `streaks` | runs of heads or repeated faces |
| `expected_value` | expectations of sums, counts, maxima and differences |

`"any"` picks a family at random.

## Non-trivial puzzles only

A generated puzzle is rejected and redrawn when:

- the answer is exactly 0 or 1, or a variance is 0;
- the condition is impossible, or always true;
- one constraint removes no state that the others keep (it is redundant).

## Difficulty

Each puzzle gets a score from 0 to 10 built from these features:

| Feature | Weight |
|---|---|
| log₁₀ of the state-space size (capped at 8) | 0.45 |
| complexity of the condition (structural events such as runs count more) | 0.35 |
| complexity of the query | 0.25 |
| log₁₀ of the answer's denominator (capped at 6) | 0.6 |
| **trap score**: the gap between the answer and the naive answer that ignores the condition | 4.0 |
| dependent variables (conditional tables or draws) | 0.8 |
| expectation or variance rather than probability | 0.6 |

The tiers are cut at the terciles of the golden puzzles' scores: **easy** up to 2.45,
**medium** up to 3.55, **hard** above. When the trap score is high, the explanation
includes a "common wrong answer" step that names the naive answer and says why it is
wrong.

## English questions

Questions are rendered by deterministic templates, for example: *"Two fair 6-sided dice
are rolled (d1, d2). Given that the highest of the dice is at least 5, what is the
probability that both dice show 5?"*

## Deduplication

`generate_batch` never returns two puzzles with the same **canonical form**. Variables
are renamed in a fixed order, and the arguments of symmetric events are sorted, so
`P(d1 > d2)` and `P(d2 > d1)` count as the same puzzle.
