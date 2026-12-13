# Puzzle of the day and Anki

## Puzzle of the day

Every date has one puzzle, the same for everyone, with no server or account involved:
the date chooses the family (rotating through all seven), the difficulty (easy on Monday
and Tuesday, medium on Wednesday and Thursday, hard from Friday to Sunday) and the
generator's seed. Puzzle #1 is 13 December 2026.

```console
$ ppe daily --date 2026-12-14
Puzzle #2 for 2026-12-14 (cards, easy)

Two items are drawn without replacement from 52 (13 heart, 39 other) (c1, c2). What is
the probability that both drawn items are heart?
...
$ ppe daily --answer       # today's puzzle, with its answer
```

In the web UI, **Puzzle of the day** in the Practice tab loads today's puzzle (by UTC
date). Solving it counts towards a *daily streak*: the number of consecutive days solved,
kept in your browser. Over HTTP: `GET /v1/daily?date=2026-12-14`.

The puzzle for a date can change between versions of the engine, when the generators
improve.

There is no shared leaderboard: that needs a server that stores scores and accounts,
which this project deliberately does without.

## Anki decks

[Anki](https://apps.ankiweb.net) is a flash-card app with spaced repetition. The engine
writes Anki's plain-text import format, with header lines that set the separator, the
note type, the deck and the tags, so the import needs no settings.

```console
$ ppe anki -n 50 --difficulty medium -o probability.txt
$ ppe anki --library -o classics.txt          # the golden puzzles
```

In Anki choose **File → Import** and pick the file. Each card's front is the question;
the back is the exact answer, its decimal value and the step-by-step explanation. Cards
are tagged `ppe`, the family and the difficulty.

In the web UI, use **Anki deck (20 puzzles)** in the Practice tab (it follows the topic
and difficulty you chose) or **Download as an Anki deck** in the Library tab. Over HTTP:
`GET /v1/export/anki?source=generated&family=dice&count=30`.
