"""The "of the day" widgets (app/widgets/of_the_day.py). Run in a browser by e2e/test_catalog_widgets.py."""

import pytest

from app.widgets.of_the_day import OF_THE_DAY_WIDGETS, _page
from app.widgets.security import scan_widget_code


def test_six_kinds():
    assert [w["key"].split("-")[0] for w in OF_THE_DAY_WIDGETS] == [
        "word", "quote", "fact", "riddle", "joke", "question",
    ]  # fmt: skip


@pytest.mark.parametrize("widget", OF_THE_DAY_WIDGETS, ids=lambda w: w["key"])
def test_each_passes_the_scan_and_loads_nothing(widget):
    scan = scan_widget_code(widget["code"])
    assert (scan["passed"], scan["issues"]) == (True, [])
    assert "http" not in widget["code"] and "__" not in widget["code"]


def test_only_riddles_and_jokes_hide_the_second_line():
    hiding = [w["key"] for w in OF_THE_DAY_WIDGETS if "var hides = true" in w["code"]]
    assert hiding == ["riddle-of-the-day", "joke-of-the-day"]


def test_an_entry_cant_close_the_script():
    assert _page("T", [("</script><b>", "x")]).count("</script>") == 1
