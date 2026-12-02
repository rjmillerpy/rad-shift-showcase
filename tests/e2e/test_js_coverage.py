"""e2e/js_coverage.py: V8 precise coverage -> per-line counts -> lcov.

The coverage dicts below have the shape Profiler.takePreciseCoverage returns;
the real round trip runs in the browser suite (RADSHIFT_JS_COVERAGE).
"""

from pathlib import Path

import pytest

from e2e import js_coverage

SOURCE = "function a() {\n  return 1;\n}\n// a comment\n\nfunction b() {\n  return 2;\n}\na();\n"
PREFIX = "var before = 0;\n"  # what the page puts ahead of the file


def _function(start: int, end: int, count: int) -> dict:
    return {"ranges": [{"startOffset": start, "endOffset": end, "count": count}]}


def _coverage(script: str, ran_b: bool) -> list[dict]:
    """The whole script ran once; function a ran once; b ran only if ran_b."""
    a_start = script.index("function a")
    b_start = script.index("function b")
    return [
        _function(0, len(script), 1),
        _function(a_start, script.index("}", a_start) + 1, 1),
        _function(b_start, script.index("}", b_start) + 1, int(ran_b)),
    ]


class TestLineHits:
    def test_counts_each_code_line_by_its_innermost_range(self):
        script = PREFIX + SOURCE
        hits = js_coverage.line_hits(SOURCE, script, _coverage(script, ran_b=False))
        # b never ran, its own first line included; the call on line 9 ran.
        assert hits == {1: 1, 2: 1, 3: 1, 6: 0, 7: 0, 8: 0, 9: 1}

    def test_leaves_out_blank_and_comment_lines(self):
        script = PREFIX + SOURCE
        hits = js_coverage.line_hits(SOURCE, script, _coverage(script, ran_b=True))
        assert 4 not in hits and 5 not in hits

    def test_returns_none_when_the_file_is_not_in_the_script(self):
        assert js_coverage.line_hits(SOURCE, "var other = 1;", []) is None

    def test_counts_offsets_in_utf16_units_as_v8_does(self):
        # The emoji is two UTF-16 units, so V8's range for b starts one unit
        # after its Python index: read unconverted, line 6 would fall outside
        # b's range and count as run.
        prefix = "var tag = '\U0001f9f6';\n"
        script = prefix + SOURCE
        extra = len(prefix.encode("utf-16-le")) // 2 - len(prefix)
        ranges = _coverage(script, ran_b=False)
        for function in ranges[1:]:
            for r in function["ranges"]:
                r["startOffset"] += extra
                r["endOffset"] += extra
        hits = js_coverage.line_hits(SOURCE, script, ranges)
        assert hits[6] == 0 and hits[9] == 1


class TestTotals:
    def test_collect_adds_up_pages_and_skips_files_a_page_lacks(self):
        totals: dict[str, js_coverage.Hits] = {}
        script = PREFIX + SOURCE
        pages = [(script, _coverage(script, ran_b=False)), (script, _coverage(script, ran_b=True))]
        js_coverage.collect(totals, {"x.js": SOURCE, "y.js": "never();"}, pages)
        assert set(totals) == {"x.js"}
        assert totals["x.js"][2] == 2 and totals["x.js"][7] == 1

    def test_unrun_lists_every_code_line_at_zero(self):
        code_lines = [1, 2, 3, 6, 7, 8, 9]
        assert js_coverage.unrun({"x.js": SOURCE})["x.js"] == dict.fromkeys(code_lines, 0)


class TestLcov:
    def test_writes_one_record_per_file(self):
        text = js_coverage.to_lcov({"b.js": {1: 0}, "a.js": {1: 3, 2: 0}})
        assert text == (
            "SF:a.js\nDA:1,3\nDA:2,0\nLF:2\nLH:1\nend_of_record\n"
            "SF:b.js\nDA:1,0\nLF:1\nLH:0\nend_of_record\n"
        )

    def test_nothing_to_report_is_empty(self):
        assert js_coverage.to_lcov({}) == ""


class TestSettings:
    def test_report_path_comes_from_the_environment(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv(js_coverage.ENV_VAR, raising=False)
        assert js_coverage.report_path() is None
        monkeypatch.setenv(js_coverage.ENV_VAR, "out/js.lcov")
        assert js_coverage.report_path() == Path("out/js.lcov")

    def test_source_files_are_the_catalog_javascript(self, tmp_path: Path):
        for folder in js_coverage.SOURCE_DIRS:
            (tmp_path / folder).mkdir(parents=True)
            (tmp_path / folder / "_common.js").write_text("x();")
        (tmp_path / "app/widgets/games/page.html").write_text("<p>")
        assert js_coverage.source_files(tmp_path) == {
            "app/widgets/games/_common.js": "x();",
            "app/widgets/gadgets/_common.js": "x();",
        }
