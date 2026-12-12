"""``ppe.service.call``: the JSON entry point used by the browser playground."""

from __future__ import annotations

import json
from typing import Any

from fastapi.testclient import TestClient

from ppe import service
from ppe.api.main import app
from ppe.library import get

client = TestClient(app)
TWO = get("two-coins").spec().model_dump(mode="json", exclude_none=True)


def call(op: str, **args: Any) -> tuple[int, Any]:
    out = json.loads(service.call(op, json.dumps(args)))
    return out["status"], out["body"]


def test_solve_matches_http_api():
    status, body = call("solve", puzzle=TWO)
    assert status == 200
    assert body == client.post("/v1/solve", json=TWO).json()
    assert body["fraction"] == "1/3"


def test_monte_carlo_and_exact():
    status, body = call("monte_carlo", puzzle=TWO, n_samples=2000, seed=1)
    assert status == 200
    assert body["method"] == "monte_carlo"
    status, body = call("exact", puzzle=TWO, method="enumeration")
    assert (status, body["method"]) == (200, "enumeration")


def test_solve_monte_carlo_method_and_auto_fallback(monkeypatch):
    status, body = call("solve", puzzle=TWO, method="monte_carlo", n_samples=1000, seed=2)
    assert status == 200
    assert body["method"] == "monte_carlo"
    big = service.parse(
        service.ParseRequest(
            variables=[{"name": f"d{i}", "domain": list("123456")} for i in range(1, 11)],
            text="P(d1 > d2 | run(2, d1..d10))",
        )
    )
    monkeypatch.setenv("PPE_MAX_STATES", "1000")
    status, body = call("solve", puzzle=big.model_dump(mode="json"), n_samples=1000, seed=2)
    assert status == 200
    assert body["method"] == "monte_carlo"
    assert "sampling" in body["reason"]


def test_explain_text_parse():
    status, body = call("explain", puzzle=TWO)
    assert status == 200
    assert body["question"].endswith("?")
    status, body = call("text", puzzle=TWO)
    assert body["text"].startswith("P(")
    status, body = call(
        "parse", variables=[{"name": "c1", "domain": ["H", "T"]}], text="P(c1 == H)"
    )
    assert status == 200
    assert body["query"] == {"type": "value_eq", "var": "c1", "value": "H"}
    assert "weights" not in body["variables"][0]


def test_generate_library_families_health():
    status, body = call("generate", family="dice", difficulty="easy", seed=3)
    assert status == 200
    assert body["family"] == "dice"
    assert call("library")[1][0]["id"] == "two-coins"
    assert "coins" in call("families")[1]["families"]
    assert call("health")[1]["status"] == "ok"


def test_errors_have_the_api_shape():
    status, body = call("solve", puzzle={"variables": [], "query": {"type": "nope"}})
    assert status == 422
    assert body["error"]["code"] == "invalid_puzzle"
    assert body["error"]["details"]
    status, body = call("parse", variables=[{"name": "c1", "domain": ["H", "T"]}], text="P(c1 ==")
    assert (status, body["error"]["code"]) == (422, "parse_error")
    status, body = call(
        "monte_carlo",
        puzzle={**TWO, "query": {"type": "distribution", "expr": {"type": "var", "name": "c1"}}},
    )
    assert (status, body["error"]["code"]) == (422, "method_not_applicable")
    status, body = call("parse", text="P(c1 == H)")
    assert body["error"]["message"] == "give at least one variable or draw"


def test_unknown_operation_and_bad_arguments():
    assert call("nope")[0] == 404
    out = json.loads(service.call("solve", "[1, 2]"))
    assert out["status"] == 422
    assert out["body"]["error"]["code"] == "invalid_request"
    out = json.loads(service.call("generate", json.dumps({"family": "nope"})))
    assert out["status"] == 422
    out = json.loads(service.call("health", ""))
    assert out["status"] == 200


def test_timeout_maps_to_504():
    status, body = service.error_response(service.SolverError("timeout", "slow"))
    assert status == 504
    assert body["error"]["code"] == "timeout"
