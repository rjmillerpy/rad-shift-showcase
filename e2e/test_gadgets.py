"""RadShift's gadgets in a real browser: each is used, not just opened.

The data sources are stubbed (their answers' shapes were copied from the live
ones, 2026-12-01), so a source being down or rate-limited fails nothing here.
radshift.storage is an in-memory copy: the real bridge has its own test
(test_widget_storage.py).
"""

import json
import re

import pytest
from playwright.sync_api import Page, Route, expect

from app.widgets.gadgets_catalog import GADGET_WIDGETS

CODE = {w["tags"][1]: w["code"] for w in GADGET_WIDGETS}
STORAGE = """<script>
var saved = window.__saved = __SAVED__;
window.radshift = { storage: {
  get: async function (k) { return saved[k]; },
  set: async function (k, v) { saved[k] = JSON.parse(JSON.stringify(v)); },
} };
</script>"""
ANSWERS = {
    "geocoding-api.open-meteo.com": {"results": [{"name": "Oslo", "country": "Norway", "latitude": 59.9, "longitude": 10.7}]},
    "api.open-meteo.com": {
        "current": {"temperature_2m": -3.4, "weather_code": 71},
        "daily": {"time": ["2026-12-01"], "weather_code": [0], "temperature_2m_max": [1.2], "temperature_2m_min": [-5.6]},
    },
    "api.coingecko.com": {"bitcoin": {"usd": 61206, "usd_24h_change": 2.47}, "dogecoin": {"usd": 0.12345, "usd_24h_change": -1.5}},
    "api.gold-api.com": {"name": "Gold", "price": 3688.8},
    "api.frankfurter.dev": {"date": "2026-11-30", "rates": {"EUR": 0.8, "GBP": 0.75, "JPY": 150}},
    "site.web.api.espn.com": {"events": [{
        "status": {"type": {"state": "in", "shortDetail": "Q3 4:10"}},
        "competitions": [{"competitors": [
            {"homeAway": "home", "score": "21", "team": {"abbreviation": "GB"}},
            {"homeAway": "away", "score": "0", "team": {"abbreviation": "CHI"}},
        ]}],
    }]},
    "earthquake.usgs.gov": {"features": [{"properties": {"mag": 6.1, "place": "10 km S of Somewhere", "time": 1764590000000}}]},
    "api.wheretheiss.at": {"latitude": -12.3, "longitude": 45.6, "altitude": 420.2, "velocity": 27600.4, "visibility": "daylight"},
}  # fmt: skip


@pytest.fixture
def gadget(page: Page):
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def _open(name: str, saved: dict | None = None, status: int = 200) -> Page:
        def answer(route: Route) -> None:
            host = re.sub(r"^https://([^/]+)/.*$", r"\1", route.request.url)
            headers = {"access-control-allow-origin": "*"}
            route.fulfill(status=status, json=ANSWERS[host], headers=headers)

        page.route(re.compile(r"^https://"), answer)
        storage = STORAGE.replace("__SAVED__", json.dumps(saved or {}))
        page.set_content(CODE[name].replace("<head>", "<head>" + storage))
        expect(page.locator("body")).to_have_attribute("data-ready", "yes")
        return page

    yield _open
    assert errors == []


def _saved(page: Page, key: str):
    return page.evaluate("key => window.__saved[key]", key)


def test_weather_finds_a_city_and_remembers_it(gadget):
    page = gadget("weather")
    page.get_by_label("City").fill("oslo")
    page.get_by_role("button", name="Find").click()
    expect(page.locator("#place")).to_have_text("Oslo, Norway")
    expect(page.locator("#now")).to_have_text("-3°C Snow")
    expect(page.locator("#days")).to_contain_text("-6° to 1°")
    assert _saved(page, "place")["name"] == "Oslo, Norway"


def test_market_mixes_kinds_of_asset(gadget):
    page = gadget("market", {"watch": ["bitcoin", "XAU", "EUR"]})
    rows = page.locator("#list li")
    expect(rows.nth(0)).to_contain_text("Bitcoin$61,206+2.47%")
    expect(rows.nth(1)).to_contain_text("Gold, per ounce$3,688.8")
    expect(rows.nth(2)).to_contain_text("Euro$1.25")
    expect(page.locator("#add")).to_be_enabled()
    page.get_by_label("Asset").select_option("dogecoin")
    page.locator("#add").click()
    expect(rows.nth(3)).to_contain_text("Dogecoin$0.12345-1.50%")
    assert _saved(page, "watch")[-1] == "dogecoin"


def test_market_tracks_something_of_yours(gadget):
    page = gadget("market", {"watch": []})
    page.get_by_label("Name", exact=True).fill("Guitar")
    page.get_by_label("Value", exact=True).fill("400")
    page.get_by_role("button", name="Track").click()
    value = page.get_by_label("Guitar value")
    value.fill("500")
    value.dispatch_event("change")
    expect(page.locator("#list")).to_contain_text("+25.00%")
    page.get_by_role("button", name="Remove").click()
    assert _saved(page, "own") == []


def test_scores_show_a_nil(gadget):
    page = gadget("scores")
    expect(page.locator("#games")).to_contain_text("CHI 0 at GB 21")
    page.get_by_label("League").select_option("hockey/nhl")
    page.wait_for_function("window.__saved.league === 'hockey/nhl'")


def test_currency_converts_and_swaps(gadget):
    page = gadget("currency")
    expect(page.locator("#result")).to_have_text("80 EUR")
    page.get_by_role("button", name="Swap").click()
    expect(page.locator("#result")).to_have_text("125 USD")


def test_clock_adds_and_removes_a_city(gadget):
    page = gadget("clock", {"zones": ["Asia/Tokyo"]})
    page.get_by_label("Time zone").select_option("Europe/Paris")
    page.get_by_role("button", name="Add").click()
    expect(page.locator("#list li")).to_have_count(2)
    page.get_by_role("button", name="Remove Asia/Tokyo").click()
    assert _saved(page, "zones") == ["Europe/Paris"]


def test_pomodoro_counts_a_finished_focus(page: Page, gadget):
    page.clock.install()
    gadget("pomodoro")
    page.get_by_role("button", name="Start").click()
    page.clock.run_for(25 * 60 * 1000 + 1000)
    expect(page.locator("#count")).to_have_text("1")
    expect(page.locator("#mode")).to_have_text("Break")
    expect(page.locator("#time")).to_have_text("05:00")


def test_todo_ticks_off_and_clears(gadget):
    page = gadget("todo")
    for item in ("milk", "eggs"):
        page.get_by_label("New item").fill(item)
        page.get_by_role("button", name="Add").click()
    page.get_by_label("milk").check()
    expect(page.locator("#left")).to_have_text("1")
    page.get_by_role("button", name="Clear finished").click()
    assert _saved(page, "items") == [{"text": "eggs", "done": False}]


def test_countdown_sorts_by_date(page: Page, gadget):
    page.clock.set_fixed_time("2026-12-01T15:00:00")
    gadget("countdown")
    for name, date in (("Party", "2026-12-31"), ("Dentist", "2026-12-02")):
        page.get_by_label("Event").fill(name)
        page.get_by_label("Date").fill(date)
        page.get_by_role("button", name="Add").click()
    expect(page.locator("#list li").nth(0)).to_contain_text("Dentisttomorrow")
    expect(page.locator("#list li").nth(1)).to_contain_text("Party30 days")


def test_iss_says_where_it_is(gadget):
    page = gadget("iss")
    expect(page.locator("#where")).to_have_text("12.3°S, 45.6°E")
    expect(page.locator("#speed")).to_contain_text("420 km up")


def test_quakes_lists_the_days(gadget):
    page = gadget("quakes")
    expect(page.locator("#count")).to_have_text("1")
    expect(page.locator("#list")).to_contain_text("6.1")


@pytest.mark.parametrize(
    ("date", "name", "lit"),
    # Published times of these phases (US Naval Observatory).
    [("2024-01-11T11:57:00Z", "New moon", 0), ("2024-01-25T17:54:00Z", "Full moon", 100),
     ("2024-01-18T03:53:00Z", "First quarter", 50)],
)  # fmt: skip
def test_moon_matches_published_phases(page: Page, gadget, date, name, lit):
    page.clock.set_fixed_time(date)
    gadget("moon")
    expect(page.locator("#name")).to_have_text(name)
    shown = int(re.match(r"\d+", page.locator("#detail").inner_text()).group())
    assert abs(shown - lit) <= 8


def test_wheel_lands_on_the_option_it_names(gadget):
    page = gadget("wheel", {"options": "A\nB\nC\nD\nE"})
    page.get_by_role("button", name="Spin").click()
    result = page.locator("#result")
    expect(result).to_have_text(re.compile("^[A-E]$"), timeout=10_000)
    # The slice under the pointer (angle 0) must be the one announced.
    under = page.evaluate(
        "options()[Math.floor(((-angle % (2*Math.PI)) + 2*Math.PI) % (2*Math.PI) / (2*Math.PI/5))]"
    )
    assert result.inner_text() == under


def test_fortune_answers(gadget):
    page = gadget("fortune")
    page.get_by_role("button", name="Ask").click()
    expect(page.locator("#ball")).not_to_have_text(re.compile(r"^(Ask me|…)$"))


def test_pet_gets_hungry_while_away_and_eats(page: Page, gadget):
    page.clock.set_fixed_time("2026-12-01T15:00:00Z")
    seen = 1796137200000 - 6 * 3600 * 1000  # six hours before
    gadget("pet", {"pet": {"name": "Bo", "food": 80, "fun": 90, "rest": 90, "seen": seen}})
    before = page.evaluate("pet.food")
    assert before == pytest.approx(20, abs=1)
    page.get_by_role("button", name="Feed").click()
    assert page.evaluate("pet.food") == pytest.approx(45, abs=1)


def test_beats_toggle_and_play(gadget):
    page = gadget("beats")
    step = page.get_by_role("button", name="Bell step 1", exact=True)
    step.click()
    expect(step).to_have_attribute("aria-pressed", "true")
    assert _saved(page, "beat")["on"][3].startswith("1")
    page.get_by_role("button", name="Play").click()
    expect(page.locator("#play")).to_have_text("Stop")
    page.get_by_role("button", name="Stop").click()


def test_pixels_draws_and_saves(gadget):
    page = gadget("pixels")
    page.get_by_role("button", name="Colour 3").click()
    page.locator("#pad").click(position={"x": 24, "y": 8})
    assert _saved(page, "art")[:3] == "020"


@pytest.mark.parametrize("name", ["weather", "market", "scores", "currency", "iss", "quakes"])
def test_a_source_that_refuses_is_explained(gadget, name):
    page = gadget(name, status=429)
    expect(page.locator("#note")).to_have_text("Too many requests. Try again in a minute.")


@pytest.mark.parametrize("name", ["weather", "market", "scores", "currency", "iss", "quakes"])
def test_a_source_that_never_answers_is_given_up_on(page: Page, name):
    """Regression: with no timeout the gadget hung with no message (seen live 2026-12-01)."""
    page.route(re.compile(r"^https://"), lambda route: None)
    quick = CODE[name].replace("FETCH_TIMEOUT_MS = 10000", "FETCH_TIMEOUT_MS = 200")
    assert quick != CODE[name]
    page.set_content(quick.replace("<head>", "<head>" + STORAGE.replace("__SAVED__", "{}")))
    expect(page.locator("#note")).to_have_text("Couldn't reach the data source.")
    expect(page.locator("body")).to_have_attribute("data-ready", "yes")
