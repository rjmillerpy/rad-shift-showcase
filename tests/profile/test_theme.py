"""Contrast checks for profile themes (app/profile/theme.py)."""

import pytest

from app.profile.constants import MIN_ACCENT_CONTRAST, MIN_TEXT_CONTRAST
from app.profile.theme import contrast_ratio, relative_luminance, theme_problems


@pytest.mark.parametrize(("colour", "luminance"), [("#000000", 0.0), ("#ffffff", 1.0)])
def test_luminance_runs_from_black_to_white(colour, luminance):
    assert relative_luminance(colour) == pytest.approx(luminance)


@pytest.mark.parametrize(
    ("first", "second", "ratio"),
    [
        ("#000000", "#ffffff", 21.0),  # the most there is
        ("#ffffff", "#000000", 21.0),  # order doesn't matter
        ("#777777", "#777777", 1.0),
        ("#767676", "#ffffff", 4.54),  # WCAG's well-known lightest AA grey on white
    ],
)
def test_contrast_matches_wcag(first, second, ratio):
    assert contrast_ratio(first, second) == pytest.approx(ratio, abs=0.01)


def test_a_readable_theme_has_no_problems():
    assert theme_problems(card="#ffffff", text="#222222", accent="#1a55c4") == []


def test_faint_text_is_named():
    (problem,) = theme_problems(card="#ffffff", text="#cccccc", accent="#1a55c4")
    assert "text colour" in problem and str(MIN_TEXT_CONTRAST) in problem


def test_a_faint_accent_is_named():
    (problem,) = theme_problems(card="#000000", text="#ffffff", accent="#222222")
    assert "accent colour" in problem and str(MIN_ACCENT_CONTRAST) in problem


def test_both_problems_at_once():
    assert len(theme_problems(card="#808080", text="#888888", accent="#858585")) == 2
