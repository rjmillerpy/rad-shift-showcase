"""Line coverage for the catalog's JavaScript, measured in the real browser.

The games' rules and the shared gadget/game code (app/widgets/games/*.js,
app/widgets/gadgets/*.js) only run inside a widget page, so the Python
coverage report can't see them. With RADSHIFT_JS_COVERAGE=<path> set, the
browser tests that open those pages (test_games.py, test_gadgets.py) record
V8's precise coverage over CDP, and this module maps it back to the source
files, which the pages inline verbatim (app/widgets/catalog_page.py), and
writes an lcov report for Sonar (sonar-project.properties).

Pure functions here; the CDP part is the `js_coverage` fixture in conftest.py.
"""

import os
from itertools import accumulate
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE_DIRS = ("app/widgets/games", "app/widgets/gadgets")
ENV_VAR = "RADSHIFT_JS_COVERAGE"

Hits = dict[int, int]  # 1-based line number -> times run


def report_path() -> Path | None:
    """Where to write the lcov report, or None when coverage isn't wanted."""
    value = os.environ.get(ENV_VAR)
    return Path(value) if value else None


def source_files(root: Path = ROOT) -> dict[str, str]:
    """Repository-relative path -> text, for every file the pages may inline."""
    return {
        str(path.relative_to(root)): path.read_text()
        for folder in SOURCE_DIRS
        for path in sorted((root / folder).glob("*.js"))
    }


def _is_code(line: str) -> bool:
    text = line.strip()
    return bool(text) and not text.startswith(("//", "/*", "*"))


def _utf16_offsets(text: str) -> list[int]:
    """offsets[i] = the UTF-16 offset of text[i]: V8 counts in UTF-16 units."""
    return [0, *accumulate(2 if ord(char) > 0xFFFF else 1 for char in text)]


def _count_at(ranges: list[tuple[int, int, int]], position: int) -> int:
    """The count of the innermost range holding `position` (V8 block coverage)."""
    holding = [r for r in ranges if r[0] <= position < r[1]]
    if not holding:
        return 0
    return min(holding, key=lambda r: r[1] - r[0])[2]


def line_hits(source: str, script: str, functions: list[dict]) -> Hits | None:
    """Per-line counts for `source` inside `script`, or None if it isn't there.

    `functions` is one script's entry from Profiler.takePreciseCoverage.
    A line counts at its first non-blank character; blank and comment-only
    lines aren't code and are left out.
    """
    start = script.find(source)
    if start < 0:
        return None
    ranges = [
        (r["startOffset"], r["endOffset"], r["count"]) for f in functions for r in f["ranges"]
    ]
    offsets = _utf16_offsets(script)
    hits: Hits = {}
    position = start
    for number, line in enumerate(source.split("\n"), start=1):
        if _is_code(line):
            first = position + len(line) - len(line.lstrip())
            hits[number] = _count_at(ranges, offsets[first])
        position += len(line) + 1
    return hits


def merge(into: dict[str, Hits], path: str, hits: Hits) -> None:
    """Adds one page's counts for a file to the totals."""
    totals = into.setdefault(path, {})
    for number, count in hits.items():
        totals[number] = totals.get(number, 0) + count


def collect(
    into: dict[str, Hits], sources: dict[str, str], scripts: list[tuple[str, list]]
) -> None:
    """Adds the counts from one page's scripts (text, functions) for every source found."""
    for script, functions in scripts:
        for path, text in sources.items():
            hits = line_hits(text, script, functions)
            if hits is not None:
                merge(into, path, hits)


def to_lcov(files: dict[str, Hits]) -> str:
    """The lcov text for the totals; every source file appears, run or not."""
    records = []
    for path in sorted(files):
        hits = files[path]
        lines = [f"DA:{number},{count}" for number, count in sorted(hits.items())]
        found, hit = len(hits), sum(1 for count in hits.values() if count)
        records.append(
            "\n".join([f"SF:{path}", *lines, f"LF:{found}", f"LH:{hit}", "end_of_record"])
        )
    return "\n".join(records) + "\n" if records else ""


def unrun(sources: dict[str, str]) -> dict[str, Hits]:
    """Zero counts for every code line, so a file no page loaded still shows as uncovered."""
    return {
        path: {n: 0 for n, line in enumerate(text.split("\n"), start=1) if _is_code(line)}
        for path, text in sources.items()
    }
