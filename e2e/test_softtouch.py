"""The Soft Touch design system holds the owner's rules in every look.

The /design gallery shows every building block. Each material and colour
theme is checked on rendered pixels (see softtouch_checks.py): readable text
over the real textures, screws clear of every edge, no hairline borders, and
no page errors. The first group of tests checks the measuring code itself.
"""

import pytest
from playwright.sync_api import Page

from e2e.softtouch_checks import (
    MATERIALS,
    THEMES,
    contrast,
    inspect,
    parse_colour,
    required_ratio,
    worst_case_ratio,
)

# --- the measuring code -----------------------------------------------------


def test_contrast_of_black_on_white_is_21() -> None:
    assert contrast((0, 0, 0), (255, 255, 255)) == pytest.approx(21, abs=0.01)


def test_colours_parse_in_every_form_the_browser_reports() -> None:
    assert parse_colour("rgb(10, 20, 30)") == (10, 20, 30, 1.0)
    assert parse_colour("rgba(10, 20, 30, 0.5)") == (10, 20, 30, 0.5)
    r, g, b, a = parse_colour("color(srgb 1 0.5 0 / 0.25)")
    assert (round(r), round(g), round(b), a) == (255, 128, 0, 0.25)


def test_large_text_needs_three_to_one_and_body_text_four_and_a_half() -> None:
    assert required_ratio(24, 400) == 3.0
    assert required_ratio(19, 700) == 3.0
    assert required_ratio(19, 400) == 4.5
    assert required_ratio(14, 700) == 4.5


def test_a_bright_speck_in_a_dark_texture_does_not_hide_a_dark_patch() -> None:
    """The worst tenth of the background decides, not the average."""
    background = [(250, 250, 250)] * 80 + [(90, 90, 90)] * 20
    assert worst_case_ratio((0, 0, 0, 1.0), background) < 4.5
    assert worst_case_ratio((0, 0, 0, 1.0), [(250, 250, 250)] * 100) > 15


def test_see_through_ink_is_blended_before_it_is_measured() -> None:
    assert worst_case_ratio((0, 0, 0, 0.0), [(255, 255, 255)] * 10) == pytest.approx(1.0)


# --- every look ---------------------------------------------------------------


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("material", MATERIALS)
def test_the_gallery_holds_the_rules(page: Page, material: str, theme: str) -> None:
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: m.type == "error" and errors.append(m.text))
    page.set_viewport_size({"width": 1280, "height": 900})
    page.goto(f"/design?material={material}&theme={theme}")
    page.wait_for_load_state("networkidle")
    page.evaluate("document.fonts.ready")

    html = page.locator("html")
    assert html.get_attribute("data-material") == material
    assert html.get_attribute("data-theme") == theme

    found = inspect(page)
    assert not errors, errors
    assert not found.low_contrast, found.low_contrast
    assert not found.tight_fasteners, found.tight_fasteners
    assert not found.borders, found.borders


def test_the_gallery_does_not_change_the_saved_look(page: Page) -> None:
    """Query parameters preview a look; they never overwrite the person's choice."""
    page.goto("/design")
    page.evaluate(
        "() => { localStorage.setItem('rs.material', 'felt'); localStorage.setItem('rs.theme', 'oat') }"
    )
    page.goto("/design?material=marble&theme=teal")
    page.wait_for_load_state("networkidle")
    assert page.evaluate("localStorage.getItem('rs.material')") == "felt"
    assert page.evaluate("localStorage.getItem('rs.theme')") == "oat"


def test_only_the_chosen_materials_stylesheet_is_downloaded(page: Page) -> None:
    sheets: list[str] = []
    page.on("request", lambda r: "/softtouch/materials/" in r.url and sheets.append(r.url))
    page.goto("/design?material=walnut&theme=plum")
    page.wait_for_load_state("networkidle")
    assert [s.rsplit("/", 1)[-1] for s in sheets] == ["walnut.css"]
