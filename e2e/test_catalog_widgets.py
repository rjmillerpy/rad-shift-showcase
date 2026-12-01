"""RadShift's own store widgets in a real browser, opened from their store pages (read-only)."""

import httpx
import pytest
from playwright.sync_api import Page, expect

OF_THE_DAY = {"Word": None, "Quote": None, "Fact": None, "Riddle": "Show the answer",
              "Joke": "Go on...", "Question": None}  # fmt: skip


@pytest.mark.parametrize(("kind", "reveal"), OF_THE_DAY.items(), ids=OF_THE_DAY.keys())
def test_of_the_day(page: Page, api: httpx.Client, kind: str, reveal: str | None) -> None:
    title = f"{kind} of the Day"
    widgets = api.get("/widgets", params={"limit": 100}).json()["widgets"]
    (found,) = [w for w in widgets if w["title"] == title]

    page.goto(f"/widgets/{found['id']}")

    widget = page.frame_locator(f"iframe[title='{title}']")
    expect(widget.locator("body")).to_have_attribute("data-ready", "yes")
    expect(widget.locator("#main")).not_to_be_empty()
    if reveal:
        expect(widget.locator("#more")).to_be_hidden()
        widget.get_by_role("button", name=reveal).click()
    expect(widget.locator("#more")).to_be_visible()


def test_the_pinned_react_runtime_still_mounts(page: Page) -> None:
    """A wrong integrity hash would make the browser refuse the script."""
    from app.widgets.compiler import compile_to_html
    from app.widgets.template_code import REACT_CODE

    page.set_content(compile_to_html(REACT_CODE, "react"))
    expect(page.get_by_role("heading", name="Task Manager")).to_be_visible()


@pytest.mark.parametrize(
    ("language", "code"),
    [
        ("vue", "Vue.createApp({ template: '<p>hello</p>' }).mount('#app')"),
        ("typescript", "const x: string = 'hello'; console.log(x);"),
        ("sql", "select 'hello' as greeting"),
        (
            "c",
            '#include <iostream>\nusing namespace std;\nint main() { cout << "hello"; return 0; }',
        ),
        ("lua", "print('hello')"),
        ("python", "print('hello')"),
        ("ruby", "puts 'hello'"),
    ],
)
def test_the_other_pinned_runtimes_still_run(page: Page, language: str, code: str) -> None:
    from app.widgets.compiler import compile_to_html

    page.set_content(compile_to_html(code, language))
    expect(page.locator("body")).to_contain_text("hello", timeout=60_000)
