"""Profile themes: colour contrast checks for the profile page editor.

A theme is a handful of named colours and a font name, never CSS, so a
profile can't inject styles or scripts. The checks here keep every theme
readable: text and links must stand out from the card they sit on.
"""

from .constants import MIN_ACCENT_CONTRAST, MIN_TEXT_CONTRAST

# WCAG 2.1 relative luminance: sRGB channels below this are linear.
_SRGB_LINEAR_LIMIT = 0.03928
_HEX_CHANNELS = (1, 3, 5)  # offsets of RR, GG, BB in "#RRGGBB"


def _channel(value: int) -> float:
    srgb = value / 255
    return srgb / 12.92 if srgb <= _SRGB_LINEAR_LIMIT else ((srgb + 0.055) / 1.055) ** 2.4


def relative_luminance(hex_colour: str) -> float:
    """Luminance of a "#RRGGBB" colour, 0 (black) to 1 (white)."""
    red, green, blue = (_channel(int(hex_colour[i : i + 2], 16)) for i in _HEX_CHANNELS)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast_ratio(first: str, second: str) -> float:
    """WCAG contrast ratio of two colours, from 1 (same) to 21 (black on white)."""
    lighter, darker = sorted((relative_luminance(first), relative_luminance(second)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def theme_problems(card: str, text: str, accent: str) -> list[str]:
    """Why a theme would be hard to read; empty when it passes."""
    problems = []
    if contrast_ratio(text, card) < MIN_TEXT_CONTRAST:
        problems.append(
            f"The text colour needs more contrast with the card colour "
            f"(at least {MIN_TEXT_CONTRAST}:1)"
        )
    if contrast_ratio(accent, card) < MIN_ACCENT_CONTRAST:
        problems.append(
            f"The accent colour needs more contrast with the card colour "
            f"(at least {MIN_ACCENT_CONTRAST}:1)"
        )
    return problems
