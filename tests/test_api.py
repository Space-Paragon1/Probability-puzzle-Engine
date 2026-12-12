"""REST API tests with FastAPI's TestClient."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from ppe import __version__
from ppe.api.main import MAX_BODY_BYTES, app
from tests.helpers import coins, dice

client = TestClient(app)

TWO = {
    "variables": coins(2),
    "constraints": [
        {"type": "count_eq", "values": ["H"], "vars": ["c1", "c2"], "op": ">=", "k": 1}
    ],
    "query": {"type": "count_eq", "values": ["H"], "vars": ["c1", "c2"], "op": "==", "k": 2},
}


def post(path: str, body: Any, **params: Any) -> Any:
    return client.post(path, json=body, params=params)


def test_health_and_ui() -> None:
    for path in ("/health", "/v1/health"):
        r = client.get(path)
        assert r.status_code == 200
        assert r.json() == {"status": "ok", "version": __version__}
    r = client.get("/")
    assert r.status_code == 200
    assert "<html" in r.text.lower()
    assert client.get("/favicon.ico").status_code == 204


@pytest.mark.parametrize("path", ["/v1/solve/exact", "/solve/exact", "/v1/solve"])
def test_exact(path: str) -> None:
    r = post(path, TWO)
    assert r.status_code == 200
    body = r.json()
    assert body["fraction"] == "1/3"
    assert body["p_given"] == "3/4"
    assert body["method"] == "enumeration"
    assert body["counts"] == {"total": 4, "given": 3, "hit": 1}


def test_exact_with_trace_and_method() -> None:
    body = post("/v1/solve/exact", TWO, trace=True, max_trace=2, method="symmetry").json()
    assert body["method"] == "symmetry"
    assert len(body["given_states"]) <= 2


def test_undefined_condition_is_200_with_null() -> None:
    spec = {
        **TWO,
        "constraints": [
            {"type": "count_eq", "values": ["H"], "vars": ["c1", "c2"], "op": ">", "k": 2}
        ],
    }
    body = post("/v1/solve/exact", spec).json()
    assert body["status"] == "undefined_condition"
    assert body["probability"] is None
    assert body["fraction"] is None


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (
            {"variables": [*coins(2), {"name": "c1", "domain": ["H", "T"]}]},
            "duplicate variable name",
        ),
        (
            {"query": {"type": "value_eq", "var": "zz", "value": "H"}},
            "query.var: unknown variable 'zz'",
        ),
        (
            {"query": {"type": "sum_eq", "vars": ["c1", "c2"], "op": "==", "k": 1}},
            "non-integer domain",
        ),
        ({"query": {"type": "nope"}}, "tag"),
    ],
)
def test_invalid_puzzles_are_422_with_structured_error(
    change: dict[str, Any], message: str
) -> None:
    r = post("/v1/solve/exact", {**TWO, **change})
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "invalid_puzzle"
    assert message in err["message"] or any(message in d["message"] for d in err["details"])


def test_state_space_too_large() -> None:
    spec = {
        "variables": dice(10, 20),
        "query": {"type": "all_distinct", "vars": [f"d{i}" for i in range(1, 11)]},
    }
    r = post("/v1/solve/exact", spec, method="enumeration")
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "state_space_too_large"
    auto = post("/v1/solve", spec, seed=1, n_samples=1000).json()
    assert auto["method"] == "monte_carlo"
    assert "estimated by sampling" in auto["reason"]


def test_solve_method_monte_carlo_and_exact() -> None:
    body = post("/v1/solve", TWO, method="monte_carlo", seed=1, n_samples=2000).json()
    assert body["method"] == "monte_carlo"
    body = post("/v1/solve", TWO, method="exact").json()
    assert body["fraction"] == "1/3"
    r = post("/v1/solve", TWO, method="dp")
    assert r.json()["method"] == "dp"


def test_method_not_applicable() -> None:
    spec = {"variables": dice(3), "query": {"type": "all_distinct", "vars": ["d1", "d2", "d3"]}}
    r = post("/v1/solve/exact", spec, method="dp")
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "method_not_applicable"


@pytest.mark.parametrize("path", ["/v1/solve/monte_carlo", "/solve/monte_carlo"])
def test_monte_carlo(path: str) -> None:
    body = post(path, TWO, seed=1, n_samples=5000, target_halfwidth=0.02).json()
    assert body["kind"] == "probability"
    lo, hi = body["confidence_interval"]
    assert lo <= 1 / 3 <= hi
    assert body["sampler"] == "rejection"


def test_monte_carlo_rejects_distribution() -> None:
    spec = {
        **TWO,
        "query": {
            "type": "distribution",
            "expr": {"type": "count", "vars": ["c1", "c2"], "values": ["H"]},
        },
    }
    r = post("/v1/solve/monte_carlo", spec)
    assert r.status_code == 422


@pytest.mark.parametrize("path", ["/v1/explain", "/solve/explain"])
def test_explain(path: str) -> None:
    body = post(path, TWO).json()
    assert body["fraction"] == "1/3"
    assert "1/3" in body["explanation"]
    assert body["steps"][0]["kind"] == "variables"
    assert body["question"].endswith("?")
    assert body["text"].startswith("P(")
    assert any(s["kind"] == "trap" for s in body["steps"])


def test_distribution_response() -> None:
    spec = {
        "variables": dice(2),
        "query": {"type": "distribution", "expr": {"type": "sum", "vars": ["d1", "d2"]}},
    }
    body = post("/v1/solve/exact", spec).json()
    entries = {e["value"]: e["fraction"] for e in body["distribution"]}
    assert entries[7] == "1/6"


def test_parse_and_text() -> None:
    req = {"variables": dice(2), "text": "P(d1 + d2 == 7 | d1 != d2)"}
    spec = post("/v1/parse", req).json()
    assert spec["query"]["type"] == "sum_eq"
    assert post("/v1/solve/exact", spec).json()["fraction"] == "1/5"
    bad = post("/v1/parse", {"variables": dice(1), "text": "P(d1 =="})
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "parse_error"
    assert post("/v1/parse", {"text": "P(x == 1)"}).status_code == 422
    unknown = post("/v1/parse", {"variables": dice(1), "text": "P(d1 == x)"})
    assert unknown.status_code == 422
    t = post("/v1/text", TWO).json()
    assert t["text"].startswith("P(count(c1, c2 == H) == 2")


def test_generation_routes() -> None:
    fams = client.get("/v1/generate").json()
    assert "dice" in fams["families"]
    body = client.get("/v1/generate/dice", params={"difficulty": "easy", "seed": 3}).json()
    assert body["family"] == "dice"
    assert body["difficulty"]["tier"] == "easy"
    assert client.get("/v1/generate/any", params={"seed": 1}).status_code == 200
    assert client.get("/v1/generate/nope").status_code == 422
    legacy = client.get("/generate/coin", params={"n_coins": 3, "seed": 1}).json()
    assert len(legacy["variables"]) == 3
    legacy = client.get("/generate/dice", params={"n_dice": 2, "seed": 1}).json()
    assert len(legacy["variables"]) == 2


def test_library_and_schema() -> None:
    lib = client.get("/v1/library").json()
    assert len(lib) >= 30
    assert {"id", "title", "question", "answer", "spec"} <= set(lib[0])
    schema = client.get("/v1/schema").json()
    assert "variables" in schema["properties"]


def test_body_size_limit() -> None:
    r = client.post(
        "/v1/solve/exact",
        content=b"{" + b" " * (MAX_BODY_BYTES + 10) + b"}",
        headers={"content-type": "application/json"},
    )
    assert r.status_code == 413
    assert r.json()["error"]["code"] == "request_too_large"


def test_body_size_limit_streaming() -> None:
    def chunks():  # type: ignore[no-untyped-def]
        for _ in range(10):
            yield b" " * (MAX_BODY_BYTES // 5)

    r = client.post(
        "/v1/solve/exact", content=chunks(), headers={"content-type": "application/json"}
    )
    assert r.status_code == 413


def test_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    import time

    from ppe.api import main

    monkeypatch.setattr(main, "REQUEST_TIMEOUT", 0.05)
    monkeypatch.setattr(main.service, "exact", lambda *a, **k: time.sleep(0.5))
    r = post("/v1/solve/exact", TWO)
    assert r.status_code == 504
    assert r.json()["error"]["code"] == "timeout"


def test_openapi_has_typed_responses() -> None:
    spec = client.get("/openapi.json").json()
    paths = spec["paths"]
    assert all(p.startswith("/v1") for p in paths)
    ok = paths["/v1/solve/exact"]["post"]["responses"]["200"]["content"]["application/json"][
        "schema"
    ]
    assert ok["$ref"].endswith("ExactResponse")
    assert "ErrorResponse" in spec["components"]["schemas"]
