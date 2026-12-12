"""Smoke and security tests for the single-page UI."""

from __future__ import annotations

import base64
import json
from typing import Any

import pytest

pytestmark = pytest.mark.e2e


def _share_param(spec: dict[str, Any]) -> str:
    raw = json.dumps(spec).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def test_page_loads_and_solves(page: Any, server_url: str) -> None:
    page.goto(server_url)
    page.click("#btn-solve-exact")
    page.wait_for_selector(".prob-pct")
    assert page.inner_text(".prob-pct").strip() == "50.00%"


def test_share_link_xss_is_rendered_as_text(page: Any, server_url: str) -> None:
    payload = '" autofocus onfocus=alert(1) x="'
    spec = {
        "variables": [{"name": "c1", "domain": ["H", "T"]}],
        "constraints": [{"type": "value_eq", "var": "c1", "value": payload}],
        "query": {"type": "count_eq", "values": [payload], "vars": ["c1"], "op": "==", "k": 1},
    }
    dialogs: list[str] = []
    page.on("dialog", lambda d: (dialogs.append(d.message), d.dismiss()))
    page.goto(f"{server_url}/?p={_share_param(spec)}")
    page.wait_for_selector(".constraint-item .c-value")
    page.wait_for_timeout(300)
    assert dialogs == []
    assert page.input_value(".constraint-item .c-value") == payload
    assert page.input_value("#query-container .c-values") == payload
    # No element picked up an injected event-handler attribute.
    assert page.locator("[onfocus]").count() == 0


def test_share_link_round_trips_unicode(page: Any, server_url: str) -> None:
    spec = {
        "variables": [{"name": "münze", "domain": ["♥", "♠"]}],
        "constraints": [],
        "query": {"type": "value_eq", "var": "münze", "value": "♥"},
    }
    page.goto(f"{server_url}/?p={_share_param(spec)}")
    page.wait_for_selector(".var-name-input")
    assert page.input_value(".var-name-input") == "münze"
    assert page.input_value(".var-domain-input") == "♥,♠"


def test_invalid_share_link_is_ignored(page: Any, server_url: str) -> None:
    bad = _share_param({"variables": "nope", "query": {}})
    page.goto(f"{server_url}/?p={bad}")
    page.wait_for_selector(".toast-error")
    # The default builder state is kept.
    assert page.input_value(".var-name-input") == "c1"
