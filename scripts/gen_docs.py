"""Generate the docs pages that come from code or from files outside docs/.

    python scripts/gen_docs.py

Writes docs/cookbook.md (the golden puzzles, solved), docs/schema.json,
docs/benchmarks.md, docs/changelog.md and docs/contributing.md. These files are
generated, so they are not committed.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
REPO = "https://github.com/Space-Paragon1/Probability-puzzle-Engine/blob/main/"
GENERATED = ["cookbook.md", "schema.json", "benchmarks.md", "changelog.md", "contributing.md"]


def _fix_links(text: str) -> str:
    """Rewrite links between repository files so they work inside the docs site."""

    def repl(m: re.Match[str]) -> str:
        target = m.group(2)
        if target.startswith(("http", "#")):
            return m.group(0)
        if target.startswith("docs/"):
            return f"]({target[len('docs/') :]})"
        return f"]({REPO}{target})"

    return re.sub(r"\]\((\.?/?)([^)]+)\)", repl, text)


def _json(obj: object) -> list[str]:
    return json.dumps(obj, indent=2).splitlines()


def cookbook() -> str:
    from ppe.dsl.text import to_text
    from ppe.library import GOLDEN
    from ppe.solve import explain, solve

    out = [
        "# Cookbook",
        "",
        "The golden puzzles: classic problems with published answers. Each is solved",
        "exactly on every commit and must match. Run any of them with",
        "`ppe library <id> | ppe solve -`, or open them in the web UI's Library view.",
        "",
    ]
    for g in GOLDEN:
        spec = g.spec()
        r = solve(spec)
        assert str(r.fraction) == g.answer, g.id  # type: ignore[union-attr]
        steps = explain(spec).steps
        trap = next((s for s in steps if s.kind == "trap"), None)
        out += [
            f"## {g.title}",
            "",
            f"*`{g.id}`* · {', '.join(g.tags)}",
            "",
            g.question,
            "",
            "```text",
            to_text(spec),
            "```",
            "",
            f"**Answer: {g.answer}** (≈ {float(r.fraction):.6g}; solved by {r.method}).",  # type: ignore[arg-type,union-attr]
            "",
        ]
        if g.notes:
            out += [g.notes, ""]
        if trap is not None:
            out += ['!!! warning "Common wrong answer"', f"    {trap.text}", ""]
        if g.source:
            out += [f"Source: {g.source}", ""]
        out += [
            '??? example "Puzzle JSON"',
            "    ```json",
            *(
                "    " + line
                for line in json.dumps(
                    spec.model_dump(mode="json", exclude_none=True), indent=2
                ).splitlines()
            ),
            "    ```",
            "",
        ]
    return "\n".join(out)


def main() -> int:
    sys.path.insert(0, str(ROOT / "src"))
    from ppe.dsl.schema import PuzzleSpec

    (DOCS / "cookbook.md").write_text(cookbook(), encoding="utf-8")
    (DOCS / "schema.json").write_text(
        json.dumps(PuzzleSpec.model_json_schema(), indent=2), encoding="utf-8"
    )
    bench = (ROOT / "benchmarks" / "BASELINE.md").read_text(encoding="utf-8")
    bench = bench.replace("# Benchmark baseline", "# Benchmarks", 1)
    bench += (
        "\n\nReproduce with `python -m benchmarks.run` "
        "(`--quick` for a smaller run, `--json` for raw numbers).\n"
    )
    (DOCS / "benchmarks.md").write_text(bench, encoding="utf-8")
    for src, dst in (("CHANGELOG.md", "changelog.md"), ("CONTRIBUTING.md", "contributing.md")):
        (DOCS / dst).write_text(
            _fix_links((ROOT / src).read_text(encoding="utf-8")), encoding="utf-8"
        )
    print("generated:", ", ".join(GENERATED))
    return 0


if __name__ == "__main__":
    sys.exit(main())
