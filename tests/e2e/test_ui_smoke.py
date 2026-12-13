"""Browser tests for the single-page UI: solving, practice, library, share links and safety."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.e2e


def _share_param(spec: dict[str, Any]) -> str:
    raw = json.dumps(spec).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _solve(page: Any) -> None:
    page.click("#btn-solve")
    page.wait_for_function(
        "document.querySelector('#results').getAttribute('aria-busy') === 'false'"
        " && !document.querySelector('#btn-solve').disabled"
    )


def test_default_puzzle_solves_exactly_with_steps(page: Any, server_url: str) -> None:
    page.goto(server_url)
    _solve(page)
    assert page.inner_text(".answer-fraction").strip() == "1/3"
    assert page.inner_text(".prob-pct").strip() == "33.33%"
    assert page.get_attribute("[role=meter]", "aria-valuetext") == "33.33%"
    assert "enumeration" in page.inner_text(".method-badge")
    page.wait_for_selector("#explanation:not([hidden]) .step-result")
    assert page.locator("#steps > li").count() >= 4
    assert "?p=" in page.url


def test_text_query_with_dice_expectation_and_distribution(page: Any, server_url: str) -> None:
    page.goto(server_url)
    page.click("text=Expected max")
    page.wait_for_selector(".answer-fraction")
    page.wait_for_function("document.querySelector('.answer-fraction').textContent === '161/36'")
    page.click("text=Sum distribution")
    page.wait_for_selector(".dist-table")
    assert page.locator(".dist-table tbody tr").count() == 11
    assert "1/6" in page.inner_text(".dist-table")


def test_draw_rows_and_custom_variables(page: Any, server_url: str) -> None:
    page.goto(server_url)
    page.click("text=Urn")
    page.wait_for_function("document.querySelector('.answer-fraction')?.textContent === '3/10'")
    assert page.input_value(".draw-population") == "red:3, blue:2"


def test_parse_errors_are_shown_inline(page: Any, server_url: str) -> None:
    page.goto(server_url)
    page.fill("#query-input", "P(c3 == H)")
    _solve(page)
    assert "unknown name 'c3'" in page.inner_text("#query-error")
    assert page.get_attribute("#query-input", "aria-invalid") == "true"
    page.fill("#query-input", "P(c1 == H)")
    assert page.inner_text("#query-error") == ""


def test_monte_carlo_and_compare(page: Any, server_url: str) -> None:
    page.goto(server_url)
    page.click("summary:has-text('Monte Carlo options')")
    page.fill("#mc-samples", "20000")
    page.fill("#mc-seed", "3")
    page.select_option("#method-select", "monte_carlo")
    _solve(page)
    assert "confidence interval" in page.inner_text(".ci-text")
    assert page.locator("svg.ci-chart[role=img]").count() == 1
    page.select_option("#method-select", "compare")
    _solve(page)
    assert page.locator(".compare .exact-result").count() == 1
    assert page.locator(".compare .mc-result").count() == 1
    assert page.locator(".compare .notice.ok, .compare .notice.warn").count() == 1


def test_json_editor_round_trip(page: Any, server_url: str) -> None:
    page.goto(server_url)
    page.click("#btn-json")
    page.wait_for_selector("#json-dialog[open]")
    spec = json.loads(page.input_value("#json-text"))
    assert spec["variables"][0]["name"] == "c1"
    spec["query"] = {"type": "value_eq", "var": "c1", "value": "H"}
    spec["constraints"] = []
    page.fill("#json-text", json.dumps(spec))
    page.click("#btn-json-apply")
    page.wait_for_selector("#json-dialog", state="hidden")
    assert page.input_value("#query-input") == "P(c1 == H)"
    page.click("#btn-json")
    page.fill("#json-text", "{not json")
    page.click("#btn-json-apply")
    assert "Invalid JSON" in page.inner_text("#json-error")
    page.fill("#json-text", json.dumps({"variables": [], "query": {"type": "nope"}}))
    page.click("#btn-json-apply")
    page.wait_for_function("document.querySelector('#json-error').textContent.includes('query')")
    page.click("#btn-json-cancel")


def test_share_link_xss_is_rendered_as_text(page: Any, server_url: str) -> None:
    payload = '"><img src=x onerror=alert(1)> autofocus onfocus=alert(2) x="'
    spec = {
        "variables": [{"name": "c1", "domain": ["H", payload]}],
        "constraints": [],
        "query": {"type": "value_eq", "var": "c1", "value": payload},
    }
    dialogs: list[str] = []
    page.on("dialog", lambda d: (dialogs.append(d.message), d.dismiss()))
    page.goto(f"{server_url}/?p={_share_param(spec)}")
    page.wait_for_selector(".answer-fraction")
    page.wait_for_timeout(300)
    assert dialogs == []
    assert page.input_value(".var-domain") == f"H,{payload}"
    assert payload in page.input_value("#query-input")
    assert page.locator("[onfocus], [onerror], img").count() == 0


def test_share_link_round_trips_unicode(page: Any, server_url: str) -> None:
    spec = {
        "variables": [{"name": "münze", "domain": ["♥", "♠"]}],
        "constraints": [],
        "query": {"type": "value_eq", "var": "münze", "value": "♥"},
    }
    page.goto(f"{server_url}/?p={_share_param(spec)}")
    page.wait_for_selector(".answer-fraction")
    assert page.input_value(".var-name") == "münze"
    assert page.input_value(".var-domain") == "♥,♠"
    assert page.inner_text(".answer-fraction") == "1/2"


@pytest.mark.parametrize(
    "bad",
    [
        {"variables": "nope", "query": {}},
        {"variables": [{"name": "c1", "domain": []}], "query": {"type": "nope"}},
    ],
)
def test_invalid_share_link_is_reported(page: Any, server_url: str, bad: dict[str, Any]) -> None:
    page.goto(f"{server_url}/?p={_share_param(bad)}")
    page.wait_for_selector(".toast-error")
    assert page.input_value(".var-name") == "c1"


def test_garbage_share_link(page: Any, server_url: str) -> None:
    page.goto(f"{server_url}/?p=%%%not-base64")
    page.wait_for_selector(".toast-error")


def test_cpt_variables_are_kept(page: Any, server_url: str) -> None:
    page.goto(f"{server_url}/#library")
    page.wait_for_selector(".library-item")
    page.fill("#library-search", "monty")
    assert page.locator(".library-item").count() == 1
    page.click(".library-item .btn-open")
    page.wait_for_function("document.querySelector('.answer-fraction')?.textContent === '2/3'")
    assert page.is_disabled(".var-row:nth-child(2) .var-name")
    assert "depends on car" in page.inner_text(".cpt-note")
    assert page.get_attribute("#tab-solve", "aria-selected") == "true"


def test_library_lists_every_golden_puzzle(page: Any, server_url: str) -> None:
    from ppe.library import GOLDEN

    page.goto(server_url)
    page.click("#tab-library")
    page.wait_for_selector(".library-item")
    assert page.locator(".library-item").count() == len(GOLDEN)
    assert page.inner_text("#library-count") == f"{len(GOLDEN)} of {len(GOLDEN)} puzzles"


def test_practice_grades_exactly_and_tracks_progress(page: Any, server_url: str) -> None:
    page.goto(f"{server_url}/#library")
    page.wait_for_selector(".library-item")
    page.fill("#library-search", "two coins, at least one head")
    page.click(".library-item .btn-practise")
    page.wait_for_selector("#practice-card:not([hidden])")
    assert "?" in page.inner_text("#practice-question")
    page.fill("#practice-answer", "0.5")
    page.click("#btn-check")
    assert "Not quite" in page.inner_text("#practice-feedback")
    assert page.inner_text("#stat-streak") == "0"
    page.fill("#practice-answer", "2/6")
    page.click("#btn-check")
    assert "Correct" in page.inner_text("#practice-feedback")
    assert page.inner_text("#stat-solved") == "1"
    assert page.inner_text("#stat-attempted") == "1"
    page.fill("#practice-answer", "one third")
    page.click("#btn-check")
    assert page.get_attribute("#practice-answer", "aria-invalid") == "true"
    page.reload()
    page.wait_for_selector("#tab-practice[aria-selected=true]")
    assert page.inner_text("#stat-solved") == "1"


def test_practice_hints_and_solution(page: Any, server_url: str) -> None:
    page.goto(f"{server_url}/#practice")
    page.select_option("#practice-family", "dice")
    page.click("#btn-new-puzzle")
    page.wait_for_selector("#practice-card:not([hidden])")
    page.click("#btn-hint")
    page.wait_for_selector("#hint-steps > li")
    assert page.locator("#hint-steps .step-result").count() == 0
    page.click("#btn-reveal")
    page.wait_for_selector("#hint-steps .step-result")
    assert "The answer is" in page.inner_text("#practice-feedback")
    assert page.is_disabled("#btn-hint")
    page.click("#btn-practice-open")
    page.wait_for_selector("#tab-solve[aria-selected=true]")
    assert page.input_value("#query-input").startswith("P(")


def test_adaptive_level_rises_after_three_clean_answers(page: Any, server_url: str) -> None:
    page.goto(f"{server_url}/#library")
    page.wait_for_selector(".library-item")
    for _ in range(3):
        page.fill("#library-search", "two coins, at least one head")
        page.click(".library-item .btn-practise")
        page.wait_for_selector("#practice-card:not([hidden])")
        page.fill("#practice-answer", "1/3")
        page.click("#btn-check")
        page.click("#tab-library")
    assert page.inner_text("#stat-level") == "Level: medium"


def test_keyboard_tabs_and_theme(page: Any, server_url: str) -> None:
    page.goto(server_url)
    page.focus("#tab-solve")
    page.keyboard.press("ArrowRight")
    assert page.evaluate("document.activeElement.id") == "tab-practice"
    assert page.is_visible("#view-practice")
    page.keyboard.press("End")
    assert page.evaluate("document.activeElement.id") == "tab-more"
    assert page.is_visible("#view-more")
    page.keyboard.press("Home")
    assert page.get_attribute("#tab-solve", "aria-selected") == "true"
    before = page.evaluate("document.documentElement.dataset.theme")
    page.click("#btn-theme")
    after = page.evaluate("document.documentElement.dataset.theme")
    assert before != after
    assert page.get_attribute("#btn-theme", "aria-pressed") == str(after == "dark").lower()
    page.focus("#query-input")
    page.keyboard.press("Control+Enter")
    page.wait_for_selector(".answer-fraction")


def test_every_form_control_has_a_label(page: Any, server_url: str) -> None:
    page.goto(server_url)
    page.click("#btn-add-draw")
    unlabeled = page.evaluate(
        """() => [...document.querySelectorAll('input, select, textarea, button')]
              .filter(el => el.offsetParent !== null || el.closest('dialog'))
              .filter(el => {
                const name = el.getAttribute('aria-label') || (el.labels && el.labels.length)
                  || (el.tagName === 'BUTTON' && el.textContent.trim()) || el.getAttribute('title');
                return !name;
              })
              .map(el => el.outerHTML.slice(0, 80))"""
    )
    assert unlabeled == []


_CONTRAST_JS = """() => {
          const parse = c => (c.match(/[\\d.]+/g) || []).map(Number);
          const lum = ([r, g, b]) => {
            const f = v => {
              v /= 255;
              return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
            };
            return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
          };
          const bgOf = el => {
            for (let e = el; e; e = e.parentElement) {
              const c = parse(getComputedStyle(e).backgroundColor);
              if (c.length >= 3 && (c.length === 3 || c[3] > 0.9)) return c.slice(0, 3);
            }
            return [255, 255, 255];
          };
          const out = [];
          const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
          while (walker.nextNode()) {
            const el = walker.currentNode.parentElement;
            if (!walker.currentNode.textContent.trim() || !el || el.offsetParent === null) continue;
            if (el.closest('.visually-hidden, button:disabled, .skip-link')) continue;
            const fg = parse(getComputedStyle(el).color).slice(0, 3);
            const L1 = lum(fg), L2 = lum(bgOf(el));
            const ratio = (Math.max(L1, L2) + 0.05) / (Math.min(L1, L2) + 0.05);
            if (ratio < 4.5) out.push(`${el.tagName}.${el.className}: ${ratio.toFixed(2)}`);
          }
          return [...new Set(out)];
        }"""


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_text_contrast_meets_wcag_aa(page: Any, server_url: str, theme: str) -> None:
    page.goto(server_url)
    page.evaluate(f"localStorage.setItem('ppe.theme', JSON.stringify('{theme}'))")
    page.reload()
    _solve(page)
    assert page.evaluate(_CONTRAST_JS) == []
    page.click("#tab-more")
    page.click("#btn-pattern")
    _more_result(page)
    assert page.evaluate(_CONTRAST_JS) == []


def _more_result(page: Any) -> str:
    page.wait_for_function(
        "!document.querySelector('#btn-pattern').disabled"
        " && !document.querySelector('#btn-chain').disabled"
        " && !document.querySelector('#btn-cont').disabled"
        " && !document.querySelector('#more-results-body .placeholder')"
    )
    return str(page.inner_text("#more-results-body"))


def test_markov_patterns_and_custom_chain(page: Any, server_url: str) -> None:
    page.goto(server_url + "#more")
    page.click("#btn-pattern")
    text = _more_result(page)
    assert page.inner_text("#more-results-body .answer-fraction") == "6"
    for part in ("HHT first", "2/3", "1/3"):
        assert part in text
    page.click("summary:has-text('First-step equations')")
    assert "E[start] = 1" in page.inner_text("#more-results-body pre")

    page.click("#btn-chain")
    page.wait_for_function(
        "document.querySelector('#more-results-body').textContent.includes('ends in 0')"
    )
    text = page.inner_text("#more-results-body")
    assert "3/4" in text
    assert "1/4" in text
    assert page.inner_text("#more-results-body .answer-fraction") == "3"

    page.fill("#chain-json", "{not json")
    page.click("#btn-chain")
    page.wait_for_selector("#more-results-body .notice.bad")
    assert "not valid JSON" in page.inner_text("#more-results-body")
    page.fill("#pattern-input", "H, HT")
    page.click("#btn-pattern")
    page.wait_for_function(
        "document.querySelector('#more-results-body').textContent.includes('contains')"
    )


def test_continuous_query(page: Any, server_url: str) -> None:
    page.goto(server_url + "#more")
    page.click("#btn-cont")
    _more_result(page)
    # P(x + y < 1 | x > 1/4) for independent uniforms = (9/32) / (3/4) = 3/8.
    value = float(page.inner_text("#more-results-body .answer-fraction").lstrip("≈ "))
    assert abs(value - 0.375) < 1e-3
    assert page.locator("#more-results-body [role=img]").count() == 1
    page.fill("#cont-vars", "x = gamma 1")
    page.click("#btn-cont")
    page.wait_for_selector("#more-results-body .notice.bad")
    assert "Line 1" in page.inner_text("#more-results-body")


def test_daily_puzzle_counts_towards_the_daily_streak(page: Any, server_url: str) -> None:
    page.goto(server_url + "#practice")
    page.click("#btn-daily")
    page.wait_for_selector("#practice-card:not([hidden])")
    assert page.inner_text("#practice-tier").startswith("Daily #")
    assert page.inner_text("#stat-daily") == "0"
    answer = page.evaluate("current.puzzle.answer")
    page.fill("#practice-answer", answer)
    page.click("#btn-check")
    page.wait_for_selector("#practice-feedback .notice.ok")
    assert page.inner_text("#stat-daily") == "1"
    page.reload()
    assert page.inner_text("#stat-daily") == "1"


def test_anki_decks_download(page: Any, server_url: str) -> None:
    page.goto(server_url + "#library")
    page.wait_for_selector(".library-item")
    with page.expect_download() as info:
        page.click("#btn-anki-library")
    path = info.value.path()
    text = Path(path).read_text(encoding="utf-8")
    assert text.startswith("#separator:tab\n#html:true")
    assert text.count("\n") > 20
    assert info.value.suggested_filename == "ppe-anki.txt"


def test_new_tab_controls_have_labels(page: Any, server_url: str) -> None:
    page.goto(server_url + "#more")
    unlabeled = page.evaluate(
        """() => [...document.querySelectorAll(
                 '#view-more input, #view-more select, #view-more textarea')]
              .filter(el => !(el.labels && el.labels.length) && !el.getAttribute('aria-label'))
              .map(el => el.id)"""
    )
    assert unlabeled == []
