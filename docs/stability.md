# Stability policy

From 1.0.0 the project follows [semantic versioning](https://semver.org).

**Stable** (breaking changes only in a new major version, with a deprecation period of at
least one minor release):

- the JSON DSL, versioned by `schema_version`. Older specs keep loading: a migration
  turns them into the current version;
- the REST API under `/v1`: routes, request and response fields, and the error shape.
  New optional fields may be added to responses;
- the `ppe` command, its options and exit codes;
- the names exported from the top-level `ppe` package, including the Markov,
  continuous, daily-puzzle and Anki functions added in 1.1.0.

**Not covered**: exact wording of explanations, reasons and error messages; the planner's
choice of method; generated puzzles for a given seed, and so the puzzle of the day for a
given date (which change as generators improve); the numerical estimates of continuous
puzzles, which can become more accurate; Monte Carlo estimates for a given seed; modules whose names start with an
underscore; and anything under `ppe.core` that is not exported from `ppe`.

Deprecated behaviour emits a `DeprecationWarning` and is listed in the changelog.
