"""The static Pyodide playground solves puzzles with no server.

Needs a local Pyodide distribution (the ``pyodide-<version>.tar.bz2`` release, unpacked):
set ``PPE_PYODIDE_DIR`` to the directory that holds ``pyodide.js``. Skipped otherwise.
"""

from __future__ import annotations

import functools
import http.server
import os
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.e2e

PYODIDE_DIR = os.environ.get("PPE_PYODIDE_DIR")


class _Handler(http.server.SimpleHTTPRequestHandler):
    pyodide_dir = ""

    def translate_path(self, path: str) -> str:
        if path.startswith("/pyodide/"):
            rel = path.split("?", 1)[0][len("/pyodide/") :]
            return str(Path(self.pyodide_dir) / rel)
        return super().translate_path(path)

    def log_message(self, *args: Any) -> None:
        pass


@pytest.fixture(scope="module")
def playground_url(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    if not PYODIDE_DIR or not (Path(PYODIDE_DIR) / "pyodide.js").exists():
        pytest.skip("set PPE_PYODIDE_DIR to a local Pyodide distribution")
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    from build_playground import build

    out = build(tmp_path_factory.mktemp("playground"), "/pyodide/")
    handler = functools.partial(
        type("H", (_Handler,), {"pyodide_dir": PYODIDE_DIR}), directory=str(out)
    )
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}/"
    server.shutdown()


def test_playground_solves_in_the_browser(page: Any, playground_url: str) -> None:
    page.set_default_timeout(120_000)
    page.goto(playground_url)
    assert "Python in your browser" in page.inner_text("#backend-badge")
    page.wait_for_function(
        "document.querySelector('#footer-version').textContent.startsWith('ppe ')"
    )
    page.click("#btn-solve")
    page.wait_for_function("document.querySelector('.answer-fraction')?.textContent === '1/3'")
    page.wait_for_selector("#explanation:not([hidden]) .step-result")
    assert page.is_hidden("#api-docs")
    page.fill("#query-input", "P(c3 == H)")
    page.click("#btn-solve")
    page.wait_for_function("document.querySelector('#query-error').textContent.includes('c3')")
    page.click("#tab-practice")
    page.click("#btn-new-puzzle")
    page.wait_for_selector("#practice-card:not([hidden])")
    page.click("#tab-solve")
    page.fill("#query-input", "P(c1 == H)")
    page.select_option("#method-select", "monte_carlo")
    page.click("#btn-solve")
    page.wait_for_selector(".mc-result .ci-text")
    page.click("#tab-library")
    page.wait_for_selector(".library-item")
    with page.expect_download() as info:
        page.click("#btn-anki-library")
    assert info.value.suggested_filename == "ppe-anki.txt"
    page.click("#tab-more")
    page.click("#btn-pattern")
    page.wait_for_function(
        "document.querySelector('#more-results-body .answer-fraction')?.textContent === '6'"
    )
    page.click("#btn-cont")
    page.wait_for_selector("#more-results-body .meter")
    page.click("#tab-practice")
    page.click("#btn-daily")
    page.wait_for_function(
        "document.querySelector('#practice-tier').textContent.startsWith('Daily')"
    )
