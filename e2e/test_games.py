"""RadShift's games in a real browser: solvers and bots play the rules, and each page is used.

The bots (game_bots.js) run in the shipped page against its own `rules`, with fixed
seeds, so results don't vary. They show a game can be won and that skill pays.
radshift.storage is an in-memory copy, as in test_gadgets.py.
"""

import json
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from app.widgets.games_catalog import GAME_WIDGETS

from .test_gadgets import STORAGE

CODE = {w["tags"][1]: w["code"] for w in GAME_WIDGETS}
BOTS = (Path(__file__).parent / "game_bots.js").read_text()
GAMES = 20

# How many of 20 games a careful player wins, at least.
CAREFUL_WINS = {
    "sock": 20, "sewing": 20, "comet": 20, "thunder": 20, "bakery": 20, "train": 17, "knitting": 20,
    "crochet": 20, "lamplighter": 20, "heist": 20, "tidepool": 20, "garden": 8, "critters": 10,
    "dungeon": 4, "slop": 20,
}  # fmt: skip


@pytest.fixture
def game(page: Page):
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def _open(name: str, saved: dict | None = None) -> Page:
        storage = STORAGE.replace("__SAVED__", json.dumps(saved or {}))
        page.set_content(CODE[name].replace("<head>", "<head>" + storage))
        expect(page.locator("body")).to_have_attribute("data-ready", "yes")
        return page

    yield _open
    assert errors == []


def _saved(page: Page, key: str):
    return page.evaluate("key => window.__saved[key]", key)


def _results(page: Page, name: str, skilled: bool) -> tuple[int, float]:
    """Wins, and the average score."""
    page.add_script_tag(content=BOTS)
    results = page.evaluate(
        "([name, skilled, n]) => Array.from({length: n}, (_, i) => bots[name](i + 1, skilled))",
        [name, skilled, GAMES],
    )
    return sum(r["won"] for r in results), sum(r["score"] for r in results) / GAMES


def test_every_game_has_a_player():
    assert set(CAREFUL_WINS) | {"cards"} == set(CODE)


@pytest.mark.parametrize("name", CAREFUL_WINS)
def test_it_can_be_won_and_skill_pays(game, name):
    page = game(name)
    careful_wins, careful = _results(page, name, True)
    random_wins, random = _results(page, name, False)
    assert careful_wins >= CAREFUL_WINS[name]
    assert random_wins < careful_wins or name == "bakery"
    assert careful > random * 1.4


@pytest.mark.parametrize("name", CODE)
def test_it_fits_a_phone(game, page, name):
    page.set_viewport_size({"width": 360, "height": 640})
    game(name)
    assert page.evaluate("document.documentElement.scrollWidth") <= 360


@pytest.mark.parametrize("name", CODE)
def test_it_plays_signed_out(page: Page, name):
    """With no storage at all a game still opens; it just forgets."""
    page.set_content(CODE[name])
    expect(page.locator("body")).to_have_attribute("data-ready", "yes")
    expect(page.locator("#note")).to_contain_text("Sign in")


# -- action games: by key, by finger, to the end ------------------------------


@pytest.mark.parametrize(
    ("name", "key", "moved"),
    [
        ("sock", "ArrowUp", "state.x > 0"),
        ("comet", "ArrowRight", "state.ship.vx > 0"),
        ("thunder", "ArrowRight", "state.x > 60"),
    ],
)
def test_keys_start_and_steer(game, name, key, moved):
    page = game(name)
    page.keyboard.down(key)
    page.wait_for_function(moved)


@pytest.mark.parametrize(
    ("name", "button", "moved"),
    [
        ("sock", "Jump", "state.x > 0"),
        ("comet", "▶", "state.ship.vx > 0"),
        ("thunder", "▶", "state.x > 60"),
    ],
)
def test_the_pad_starts_and_steers(game, name, button, moved):
    page = game(name)
    page.get_by_role("button", name=button, exact=True).hover()
    page.mouse.down()
    page.wait_for_function(moved)


def test_a_dragged_pointer_steers(game):
    page = game("comet")
    page.locator("#board").hover(position={"x": 400, "y": 40})
    page.mouse.down()
    page.wait_for_function("state.ship.vx > 5")


@pytest.mark.parametrize("name", ["sock", "comet", "thunder"])
def test_an_ended_game_says_so_and_restarts(game, name):
    page = game(name)
    page.keyboard.down("ArrowRight" if name != "sock" else "ArrowUp")
    page.wait_for_function("going")
    page.keyboard.up("ArrowRight" if name != "sock" else "ArrowUp")
    page.evaluate("for (let i = 0; i < 20000 && going; i++) step(1 / 60)")
    expect(page.locator("#note")).not_to_be_empty()
    page.locator("#again").click()
    expect(page.locator("#note")).to_be_empty()
    assert page.evaluate("state.over") is False


def test_sewing_a_finished_piece_moves_to_the_next_and_is_saved(game):
    page = game("sewing")
    page.get_by_role("button", name="Start seam").click()
    page.evaluate("while (going) { input.keys = {}; state.x = state.line(state.y); step(1 / 60); }")
    expect(page.locator("#note")).to_contain_text("Tea towel finished")
    assert (_saved(page, "level"), _saved(page, "best")) == (1, 100)
    page.locator("#again").click()
    expect(page.locator("#name")).to_have_text("Cushion cover")


def test_bakery_bakes_an_order(game):
    page = game("bakery")
    page.get_by_role("button", name="Open the bakery").click()
    page.wait_for_function("state.orders.length > 0")
    page.evaluate("state.orders = [{ bread: 'roll', left: 60 }]; state.orderIn = 99")
    page.get_by_role("button", name="Mix 🥯 Roll").click()
    page.evaluate("state.shelves[0].time = 7")
    page.locator("#shelves button").first.click()
    page.evaluate("state.ovens[0].time = 6")
    page.locator("#ovens button").first.click()
    expect(page.locator("#earned")).to_have_text("8")


def test_bakery_pauses(game):
    page = game("bakery")
    page.get_by_role("button", name="Open the bakery").click()
    page.get_by_role("button", name="Pause").click()
    left = page.evaluate("state.left")
    page.wait_for_timeout(300)
    assert page.evaluate("state.left") == left


def test_train_builds_improves_and_sends_a_wave(game):
    page = game("train")
    mount = page.get_by_role("button", name="Upper mount, car 1")
    mount.click()
    expect(page.locator("#cash")).to_have_text("70")
    mount.click()
    expect(page.locator("#cash")).to_have_text("25")
    expect(mount).to_contain_text("🏹2")
    page.locator("#wave").click()
    expect(page.locator("#count")).to_have_text("1")
    page.wait_for_function("state.raiders.length > 0")


# -- turn-based games ---------------------------------------------------------


def test_knitting_wrong_side_swaps_the_stitch(game):
    page = game("knitting")
    for _ in range(6):
        page.keyboard.press("k")
    expect(page.locator("#side")).to_contain_text("WRONG side")
    page.keyboard.press("p")  # charted purl, worked knit
    expect(page.locator("#drops")).to_have_text("1")
    for _ in range(18):
        page.keyboard.press("k")
    expect(page.locator("#note")).to_have_text("Garter scarf bound off. Score 85.")
    assert _saved(page, "best") == 85


def test_crochet_a_wrong_count_pulls_the_round_out(game):
    page = game("crochet")
    for _ in range(6):
        page.get_by_role("button", name="sc", exact=True).click()
    expect(page.locator("#note")).to_contain_text("wrong count")
    for _ in range(6):
        page.get_by_role("button", name="inc", exact=True).click()
    expect(page.locator("#round")).to_have_text("Round 3 of 6")


def test_lamplighter_shows_an_answer_without_counting_it(game):
    page = game("lamplighter")
    page.get_by_role("button", name="Show answer").click()
    expect(page.locator("#cells [aria-label='window, lit']")).to_have_count(3)
    expect(page.locator("#lit")).to_have_text("0")


def test_lamplighter_counts_a_street_you_lit(game):
    page = game("lamplighter", {"done": 2})
    # One turn away from the answer.
    page.evaluate("rules.reveal(state); state.won = false")
    broken = page.evaluate(
        "state.cells.findIndex((c, i) => { if (!/mirror|prism/.test(c.kind)) return false; c.turned = !c.turned; if (!rules.solved(state)) return true; c.turned = !c.turned; return false; })"
    )
    page.evaluate("draw()")
    page.locator("#cells button").nth(broken).click()
    expect(page.locator("#lit")).to_have_text("3")
    assert _saved(page, "done") == 3


def test_heist_solved_by_key_is_todays_best(game):
    page = game("heist")
    keys = {"up": "ArrowUp", "down": "ArrowDown", "left": "ArrowLeft", "right": "ArrowRight", "wait": " "}  # fmt: skip
    for move in page.evaluate("rules.solve(state.level)"):
        page.keyboard.press(keys[move])
    expect(page.locator("#note")).to_contain_text("the fewest possible!")
    assert _saved(page, "day")["steps"] == page.evaluate("state.par")


def test_heist_every_day_for_two_years_can_be_solved(game):
    page = game("heist")
    failed = page.evaluate(
        "() => { const bad = []; for (let d = daySeed(); d < daySeed() + 730; d++) { try { if (!rules.solve(rules.start(d).level)) bad.push(d); } catch (e) { bad.push(d); } } return bad; }"
    )
    assert failed == []


def test_lamplighter_three_hundred_streets_can_be_lit(game):
    page = game("lamplighter")
    assert (
        page.evaluate(
            "() => { let n = 0; for (let i = 1; i <= 300; i++) { const s = rules.start(i, i % rules.LEVELS); if (!rules.solved(s) && rules.reveal(s)) n++; } return n; }"
        )
        == 300
    )


def test_tidepool_spends_a_nudge(game):
    page = game("tidepool")
    page.get_by_role("button", name="Add crab").click()
    expect(page.locator("#nudges")).to_have_text("9")
    page.get_by_role("button", name="Just watch").click()
    expect(page.locator("#tide")).to_have_text("2")
    expect(page.locator("#nudges")).to_have_text("9")


def test_garden_plays_a_card_and_offers_one_after_a_win(game):
    page = game("garden")
    page.evaluate("state.hand = ['snip']; state.weed.hp = 6; draw()")
    page.locator("#hand button").click()
    expect(page.locator("#fight")).to_have_text("1")
    expect(page.locator("#hand button")).to_have_count(4)
    page.locator("#hand button").first.click()
    assert page.evaluate("state.deck.length") == 11
    expect(page.locator("#weed")).to_contain_text("Bindweed")


def test_critters_swap_and_fight(game):
    page = game("critters")
    page.get_by_role("button", name="Send in").nth(1).click()
    expect(page.locator("#log")).to_contain_text("Go,")
    page.get_by_role("button", name="Heavy").click()
    expect(page.locator("#log")).not_to_contain_text("Go,")


def test_dungeon_hides_a_blurred_post_until_looked_at(game):
    page = game("dungeon")
    page.evaluate(
        "state.post = { kind: 'trap', text: 'Free armor', power: 4, hp: 5, blurred: true }; draw()"
    )
    expect(page.locator("#post")).not_to_contain_text("Free armor")
    page.get_by_role("button", name="Look twice").click()
    expect(page.locator("#post")).to_contain_text("Free armor")
    page.get_by_role("button", name="Scroll past").click()
    expect(page.locator("#depth")).to_have_text("2")
    expect(page.locator("#focus")).to_have_text("8")


def test_slop_explains_each_answer_and_saves_the_best(game):
    page = game("slop")
    for _ in range(10):
        page.locator("#slop" if page.evaluate("state.posts[state.at].slop") else "#not").click()
        expect(page.locator("#why")).to_contain_text("✓")
    expect(page.locator("#post")).to_contain_text("10 of 10 right")
    assert _saved(page, "best") == 110


# -- card games ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("variant", "cards"), [("klondike", 52), ("freecell", 52), ("spider", 104)]
)
def test_cards_are_never_lost_or_copied(game, variant, cards):
    """Thousands of random legal and illegal moves keep every card exactly once (twice for spider)."""
    page = game("cards")
    counts = page.evaluate(
        """variant => {
          const s = rules.start(variant, 7), dice = rng(7), ats = ["pile", "cell", "waste", "home", "pile"];
          for (let i = 0; i < 4000; i++) {
            const place = () => { const at = pick(dice, ats), n = at === "pile" ? s.piles.length : at === "waste" ? 1 : 4; const i = below(dice, n); return { at, i, from: at === "pile" ? below(dice, s.piles[i].length + 1) : 0 }; };
            const from = place(), to = place();
            if ((from.at === "cell" || to.at === "cell") && !s.cells.length) continue;
            if ((from.at === "home" || to.at === "home") && !s.homes.length) continue;
            rules.move(s, from, to);
            if (i % 50 === 0) rules.deal(s);
          }
          const all = [].concat(...s.piles, ...s.homes, s.stock, s.waste, s.cells.filter(c => c !== null));
          return [all.length + 13 * s.sets, s.moves];
        }""",
        variant,
    )
    assert counts[0] == cards
    assert counts[1] > 5


@pytest.mark.parametrize(
    ("variant", "onto", "card", "allowed"),
    [
        ("klondike", [12 + 13], [11], True),  # black queen on red king
        ("klondike", [12 + 13], [11 + 26], False),  # red on red
        ("klondike", [], [11], False),  # only kings start a pile
        ("klondike", [], [12], True),
        ("freecell", [], [3], True),
        ("freecell", [5], [4 + 13], True),
        ("spider", [39 + 5], [39 + 4], True),
        ("spider", [39 + 5], [39 + 3], False),
    ],
)  # fmt: skip
def test_cards_build_by_the_rules(game, variant, onto, card, allowed):
    page = game("cards")
    moved = page.evaluate(
        """([variant, onto, card]) => {
          const s = rules.start(variant, 1);
          s.piles[0] = onto; s.piles[1] = card; s.down[0] = s.down[1] = 0;
          return rules.move(s, { at: "pile", i: 1, from: 0 }, { at: "pile", i: 0 });
        }""",
        [variant, onto, card],
    )
    assert moved is allowed


def test_freecell_moves_only_as_many_as_fit_through_the_cells(game):
    page = game("cards")
    run = [4 + 13, 3, 2 + 13]
    results = page.evaluate(
        """run => [0, 2].map(free => {
          const s = rules.start("freecell", 1);
          s.piles[0] = [5]; s.piles[1] = run.slice();
          s.cells = [0, 1, 2, 3].map(i => i < free ? null : 40 + i);
          return rules.move(s, { at: "pile", i: 1, from: 0 }, { at: "pile", i: 0 });
        })""",
        run,
    )
    assert results == [False, True]


def test_spider_clears_a_full_run(game):
    page = game("cards")
    assert page.evaluate(
        """() => {
          const s = rules.start("spider", 1);
          s.piles[0] = Array.from({ length: 12 }, (_, i) => 39 + 12 - i); s.piles[1] = [39]; s.down[0] = s.down[1] = 0;
          rules.move(s, { at: "pile", i: 1, from: 0 }, { at: "pile", i: 0 });
          return [s.sets, s.piles[0].length];
        }"""
    ) == [1, 0]


@pytest.mark.parametrize("variant", ["freecell", "spider"])
def test_cards_other_games_fit_a_phone(game, page, variant):
    page.set_viewport_size({"width": 360, "height": 640})
    game("cards")
    page.get_by_label("Game").select_option(variant)
    assert page.evaluate("document.documentElement.scrollWidth") <= 360


def test_cards_tap_to_move_undo_and_win(game):
    page = game("cards", {"wins": 4})
    # One card from winning, then back, then again.
    page.evaluate(
        """() => { state.homes = [0, 1, 2, 3].map(s => Array.from({ length: s === 3 ? 12 : 13 }, (_, r) => s * 13 + r));
          state.piles = [[51], [], [], [], [], [], []]; state.down = [0, 0, 0, 0, 0, 0, 0]; state.stock = [24]; state.waste = []; draw(); }"""
    )
    page.get_by_role("button", name="Stock (1)").click()
    page.get_by_role("button", name="Undo").click()
    expect(page.get_by_role("button", name="Stock (1)")).to_be_visible()
    page.get_by_role("button", name="K♠").click()
    page.get_by_role("button", name="K♠").click()
    expect(page.locator("#note")).to_contain_text("You won")
    assert _saved(page, "wins") == 5
