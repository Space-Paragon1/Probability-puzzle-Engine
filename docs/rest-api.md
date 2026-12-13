# REST API

`ppe serve` (or `uvicorn ppe.api.main:app`) serves the API under `/v1`, the web UI at
`/`, and interactive OpenAPI docs at `/docs`. Every response has a typed model in the
OpenAPI schema.

| Route | Purpose |
|---|---|
| `POST /v1/solve` | the best method; query `method=auto\|exact\|enumeration\|symmetry\|dp\|monte_carlo`, `n_samples`, `confidence`, `seed`, `trace`, `max_trace` |
| `POST /v1/solve/exact` | exact only; `method=auto\|enumeration\|symmetry\|dp` |
| `POST /v1/solve/monte_carlo` | sampling; `n_samples`, `confidence`, `seed`, `target_halfwidth`, `sampler` |
| `POST /v1/explain` | an exact answer with structured steps, an English question and the text form |
| `POST /v1/parse` | `{"variables", "draws", "text"}` → a puzzle |
| `POST /v1/text` | a puzzle → `{"text", "question"}` |
| `GET /v1/generate/{family}` | a generated puzzle; `difficulty`, `seed` |
| `GET /v1/generate` | the families and difficulties |
| `GET /v1/library` | the golden puzzles with specs and answers |
| `POST /v1/markov` | an absorbing chain or pattern puzzle → exact expected steps and absorption probabilities ([Markov chains](markov.md)) |
| `POST /v1/continuous` | continuous variables and a `P(...)`/`E(...)` query → an estimate with an error estimate ([Continuous distributions](continuous.md)) |
| `GET /v1/daily` | the puzzle of the day; `date=YYYY-MM-DD` |
| `GET /v1/export/anki` | an Anki import file (`text/plain`); `source=generated\|library`, `family`, `count`, `difficulty`, `seed` |
| `GET /v1/schema` | the puzzle JSON Schema |
| `GET /v1/health` | `{"status": "ok", "version"}` |

The request body of the solve routes is the puzzle itself.

```console
$ curl -s localhost:8000/v1/solve -H 'content-type: application/json' \
    -d '{"variables":[{"name":"c1","domain":["H","T"]}],"query":{"type":"value_eq","var":"c1","value":"H"}}'
{"method":"enumeration","reason":"...","status":"ok","kind":"probability","probability":0.5,"fraction":"1/2",...}
```

## Errors

Every error has the same shape:

```json
{"error": {"code": "invalid_puzzle", "message": "constraints[0].var: unknown variable 'zz'",
           "details": [{"loc": ["body", "constraints", 0], "message": "..."}]}}
```

| Status | `code` | When |
|---|---|---|
| 413 | `request_too_large` | the body is over `PPE_MAX_BODY_BYTES` (64 KB) |
| 422 | `invalid_puzzle`, `parse_error`, `state_space_too_large`, `method_not_applicable`, … | the puzzle is invalid or cannot be solved as asked |
| 504 | `timeout` | the solve took longer than `PPE_REQUEST_TIMEOUT` (20 s) |

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `PPE_MAX_STATES` | 10,000,000 | step limit for the exact solvers |
| `PPE_MAX_BODY_BYTES` | 65,536 | request body limit |
| `PPE_REQUEST_TIMEOUT` | 20 | seconds per request; Monte Carlo stops at half of it |
