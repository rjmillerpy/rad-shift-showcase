"""Measurements for the Soft Touch design system (used by test_softtouch.py).

The owner's standing rules for the look, checked on real rendered pixels
rather than on CSS values, because text sits on photographic textures that
no stylesheet-based checker (axe included) can see:

- every text item reaches 4.5:1 (3:1 for large text) against the darker or
  brighter tenth of the pixels behind it, measured with the text hidden;
- screws and pins never touch an element's edge, rounded corners included;
- no hairline borders in the chrome (the focus ring and forced-colours
  borders are the only exceptions, and neither is active in these tests).
"""

import io
import re
from dataclasses import dataclass

from PIL import Image
from playwright.sync_api import Page

# Mirrors MATERIALS and THEMES in the frontend's src/lib/softtouch/materials.ts.
MATERIALS = (
    "rubber",
    "felt",
    "leather",
    "glass",
    "ceramic",
    "walnut",
    "marble",
    "paper",
    "linen",
    "carbon",
    "aluminium",
    "obsidian",
)
THEMES = ("white", "plum", "graphite", "teal", "tomato", "oat", "lilac")

MIN_CLEARANCE_PX = 4.0

_TEXT_ITEMS = r"""() => {
  const out = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let node;
  while ((node = walker.nextNode())) {
    if (!/[\p{L}\p{N}]/u.test(node.textContent)) continue;  // emoji bring their own colours
    const el = node.parentElement;
    if (el.closest('svg, .fx, [aria-hidden="true"]')) continue;
    const style = getComputedStyle(el);
    if (style.visibility === 'hidden' || +style.opacity === 0) continue;
    // Text faded out with an ancestor (a hover-only caption) is not on screen.
    let alpha = 1;
    for (let a = el; a && alpha >= 0.05; a = a.parentElement) alpha *= +getComputedStyle(a).opacity;
    if (alpha < 0.05) continue;
    const range = document.createRange();
    range.selectNodeContents(node);
    const full = range.getBoundingClientRect();
    // Only the part that shows: a line clamp or a scrolled grid clips the rest,
    // and pixels outside the clip belong to whatever is painted there.
    let l = full.left, t = full.top, r = full.right, b = full.bottom;
    for (let a = el; a && a !== document.body; a = a.parentElement) {
      const cs = getComputedStyle(a);
      if (cs.overflowX === 'visible' && cs.overflowY === 'visible') continue;
      const c = a.getBoundingClientRect();
      if (cs.overflowX !== 'visible') { l = Math.max(l, c.left); r = Math.min(r, c.right); }
      if (cs.overflowY !== 'visible') { t = Math.max(t, c.top); b = Math.min(b, c.bottom); }
    }
    const box = {x: l, y: t, width: r - l, height: b - t};
    if (box.width < 2 || box.height < 2) continue;
    const hit = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
    if (box.y + box.height / 2 < innerHeight && hit && !el.contains(hit) && !hit.contains(el)) continue;
    out.push({text: node.textContent.trim().slice(0, 40), color: style.color,
              size: parseFloat(style.fontSize), weight: +style.fontWeight,
              x: box.x + scrollX, y: box.y + scrollY, w: box.width, h: box.height});
  }
  return out;
}"""

_FASTENERS = r"""() => {
  const out = [];
  for (const fx of document.querySelectorAll('.fx')) {
    const s = getComputedStyle(fx);
    if (s.display === 'none' || s.visibility === 'hidden' || +s.opacity < 0.05) continue;
    const r = fx.getBoundingClientRect();
    if (r.width < 2) continue;
    const host = fx.closest('.surface') || fx.parentElement;
    const h = host.getBoundingClientRect();
    const hs = getComputedStyle(host);
    const pad = r.width * 0.08;  // the shadow sprite reaches a little down and right
    const b = {l: r.left, t: r.top, r: r.right + pad, b: r.bottom + pad};
    let clear = Math.min(b.l - h.left, b.t - h.top, h.right - b.r, h.bottom - b.b);
    const corners = [
      [h.left, h.top, parseFloat(hs.borderTopLeftRadius) || 0, b.l, b.t],
      [h.right, h.top, parseFloat(hs.borderTopRightRadius) || 0, b.r, b.t],
      [h.left, h.bottom, parseFloat(hs.borderBottomLeftRadius) || 0, b.l, b.b],
      [h.right, h.bottom, parseFloat(hs.borderBottomRightRadius) || 0, b.r, b.b],
    ];
    for (const [cx, cy, R, px, py] of corners) {
      if (R <= 0) continue;
      const ccx = cx + (cx === h.left ? R : -R), ccy = cy + (cy === h.top ? R : -R);
      const inX = cx === h.left ? px < ccx : px > ccx;
      const inY = cy === h.top ? py < ccy : py > ccy;
      if (inX && inY) clear = Math.min(clear, R - Math.hypot(px - ccx, py - ccy));
    }
    out.push({host: String(host.className).slice(0, 50), clear});
  }
  return out;
}"""

_BORDERS = r"""() => {
  const found = new Set();
  for (const el of document.querySelectorAll('body *')) {
    if (el.closest('svg, .fx')) continue;
    const s = getComputedStyle(el);
    const r = el.getBoundingClientRect();
    if (r.width < 4 || r.height < 4 || s.visibility === 'hidden') continue;
    for (const side of ['Top', 'Right', 'Bottom', 'Left']) {
      const w = parseFloat(s['border' + side + 'Width']);
      const c = s['border' + side + 'Color'];
      if (w > 0 && s['border' + side + 'Style'] !== 'none' && !/rgba\(.*, 0\)|transparent/.test(c)) {
        found.add(el.tagName.toLowerCase() + '.' + String(el.className).slice(0, 40) + ' ' + side);
        break;
      }
    }
  }
  return [...found];
}"""

_STILL = "*,*::before,*::after{transition:none!important;animation:none!important}"
_HIDE_TEXT = (
    "*,*::before,*::after{color:transparent!important;text-shadow:none!important;"
    "-webkit-text-fill-color:transparent!important;"
    "-webkit-text-stroke:0!important;caret-color:transparent!important}"
    "::placeholder{color:transparent!important}"
)


_HIDE_TEXT_INLINE = """() => { for (const el of document.querySelectorAll('*')) {
    for (const [k, v] of [['color', 'transparent'], ['-webkit-text-fill-color', 'transparent'],
                          ['text-shadow', 'none'], ['-webkit-text-stroke', '0']])
        el.style.setProperty(k, v, 'important');
} }"""


def parse_colour(value: str) -> tuple[float, float, float, float]:
    """rgb()/rgba()/color(srgb ...) as 0-255 channels plus alpha."""
    value = value.strip()
    if value.startswith("color("):
        body = value[value.index("(") + 1 : value.rindex(")")].split(None, 1)[1]
        rgb, _, alpha = body.partition("/")
        r, g, b = (float(x) * 255 for x in rgb.split()[:3])
        return r, g, b, float(alpha) if alpha.strip() else 1.0
    nums = [float(x) for x in re.findall(r"-?\d*\.?\d+(?:e-?\d+)?", value)]
    r, g, b = nums[:3]
    return r, g, b, nums[3] if len(nums) > 3 else 1.0


def luminance(rgb: tuple[float, float, float]) -> float:
    def channel(v: float) -> float:
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(v) for v in rgb[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    la, lb = luminance(a), luminance(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def required_ratio(size_px: float, weight: int) -> float:
    large = size_px >= 24 or (size_px >= 18.66 and weight >= 700)
    return 3.0 if large else 4.5


def worst_case_ratio(
    ink: tuple[float, float, float, float], pixels: list[tuple[int, int, int]]
) -> float:
    """The tenth-percentile contrast of the ink over the pixels behind it."""
    r, g, b, a = ink
    ratios = []
    step = max(1, len(pixels) // 400)
    for px in pixels[::step]:
        fg = (r * a + px[0] * (1 - a), g * a + px[1] * (1 - a), b * a + px[2] * (1 - a))
        ratios.append(contrast(fg, px))
    ratios.sort()
    return ratios[len(ratios) // 10]


@dataclass
class TextItem:
    text: str
    ratio: float
    need: float


@dataclass
class Findings:
    low_contrast: list[str]
    tight_fasteners: list[str]
    borders: list[str]


def measure_text(page: Page) -> list[TextItem]:
    """The contrast of every visible text item. Leaves the text hidden afterwards."""
    page.add_style_tag(content=_STILL)
    page.wait_for_timeout(150)
    items = page.evaluate(_TEXT_ITEMS)
    page.add_style_tag(content=_HIDE_TEXT)
    # A page rule with !important and higher specificity (a text fill colour,
    # for one) would beat the sheet above and leave its text painted, to be
    # measured against itself. An inline !important beats every sheet.
    page.evaluate(_HIDE_TEXT_INLINE)
    page.wait_for_timeout(100)
    shot = Image.open(io.BytesIO(page.screenshot(full_page=True))).convert("RGB")
    measured = []
    for item in items:
        box = (
            int(item["x"]),
            int(item["y"]),
            max(int(item["x"] + item["w"]), int(item["x"]) + 1),
            max(int(item["y"] + item["h"]), int(item["y"]) + 1),
        )
        crop = shot.crop(box)
        grid = crop.load()
        pixels = [grid[x, y] for y in range(crop.height) for x in range(crop.width)]
        if not pixels:
            continue
        ratio = worst_case_ratio(parse_colour(item["color"]), pixels)
        measured.append(TextItem(item["text"], ratio, required_ratio(item["size"], item["weight"])))
    return measured


def inspect(page: Page) -> Findings:
    """Measure the page as it is now. Leaves the text hidden afterwards."""
    page.add_style_tag(content=_STILL)
    page.wait_for_timeout(150)
    fasteners = page.evaluate(_FASTENERS)
    borders = page.evaluate(_BORDERS)
    low = [f"{t.text!r} {t.ratio:.2f} < {t.need}" for t in measure_text(page) if t.ratio < t.need]
    tight = [f"{f['host']} {f['clear']:.1f}px" for f in fasteners if f["clear"] < MIN_CLEARANCE_PX]
    return Findings(low, tight, borders)
