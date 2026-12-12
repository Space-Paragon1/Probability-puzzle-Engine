"""Build the static browser playground: the web UI running the solver through Pyodide.

    python scripts/build_playground.py --out site/playground

The output is a directory of static files (index.html plus the package wheel) that any
static host can serve, GitHub Pages included. No server is needed: the page loads
Pyodide from a CDN (or ``--pyodide-url``) and installs the wheel in the browser.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PYODIDE = "https://cdn.jsdelivr.net/pyodide/v0.29.5/full/"
MARKER = "<script>\n'use strict';"


def build_wheel(dest: Path) -> Path:
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(
            [sys.executable, "-m", "build", "--wheel", "--outdir", tmp, str(ROOT)],
            check=True,
            capture_output=True,
        )
        (wheel,) = Path(tmp).glob("*.whl")
        target = dest / wheel.name
        shutil.copy(wheel, target)
    return target


def build(out: Path, pyodide_url: str) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.whl"):
        old.unlink()
    wheel = build_wheel(out)
    html = (ROOT / "src" / "ppe" / "static" / "index.html").read_text(encoding="utf-8")
    if MARKER not in html:
        raise SystemExit("could not find the main <script> in index.html")
    config = {"backend": "pyodide", "wheel": wheel.name, "pyodideUrl": pyodide_url}
    inject = f"<script>window.PPE_CONFIG = {json.dumps(config)};</script>\n"
    (out / "index.html").write_text(html.replace(MARKER, inject + MARKER, 1), encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=ROOT / "site" / "playground")
    ap.add_argument("--pyodide-url", default=DEFAULT_PYODIDE, help="Pyodide 'full' directory URL")
    args = ap.parse_args(argv)
    out = build(args.out, args.pyodide_url)
    print(f"playground written to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
