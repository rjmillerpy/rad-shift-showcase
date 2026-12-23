"""The picks catalogue: small puzzles and short stories for "might be your thing".

Written here, so they need no network, key or paid model. Each has taste tags
(what someone might be into), never a difficulty: every puzzle has a hint and
an answer a tap away, and nothing is timed or scored. `art` names the
illustration the frontend draws.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Item:
    id: str
    kind: str  # "puzzle" | "story"
    title: str
    teaser: str
    body: str
    art: str
    tags: tuple[str, ...]
    hint: str | None = None
    answer: str | None = None


# How a tag reads in "you liked the one with ..." (taste, never skill).
TAG_PHRASES = {
    "locks": "the one with the locks",
    "mystery": "the mystery one",
    "words": "the word one",
    "numbers": "the one with the numbers",
    "maps": "the map one",
    "night": "the one at night",
    "trains": "the train one",
    "animals": "the one with the cat",
    "letters": "the one about the letter",
    "time": "the clock one",
    "sea": "the one by the sea",
    "growing": "the garden one",
    "cozy": "the cozy one",
    "spooky": "the slightly spooky one",
}

PUZZLES: tuple[Item, ...] = (
    Item(
        "p-spare-key",
        "puzzle",
        "the spare key",
        "three keys. two doors. slightly annoying.",
        "one of these keys opens the back door. a and b are identical. "
        "c looks different. i tried a and it didn't work. which one do i try next?",
        "keys",
        ("locks", "mystery"),
        hint="would b do anything a couldn't?",
        answer="c. trying b would be like trying a again.",
    ),
    Item(
        "p-two-clocks",
        "puzzle",
        "two clocks",
        "neither clock's right. helpful.",
        "the kitchen clock says 3:10. the hall clock says 2:50. "
        "one's ten minutes fast and one's ten minutes slow. what time is it?",
        "clock",
        ("time", "numbers"),
        hint="the real time's halfway between the two.",
        answer="3:00.",
    ),
    Item(
        "p-platform",
        "puzzle",
        "which platform",
        "the board's broken. of course it is.",
        "the platforms go 1, 2, 3 in a row. the train to the coast "
        "isn't on 1 or right next to it. where do we go?",
        "train",
        ("trains", "maps"),
        hint="which one's right next to 1?",
        answer="platform 3. that leaves a whole platform between us and 1.",
    ),
    Item(
        "p-cat-box",
        "puzzle",
        "the cat and the boxes",
        "the cat's hiding. the boxes are being weird about it.",
        "the cat's in one of three boxes. only one note is true.\n\n"
        "box 1 says 'the cat's in here.'\n"
        "box 2 says 'the cat's not in here.'\n"
        "box 3 says 'the cat's not in box 1.'\n\n"
        "where's the cat?",
        "cat",
        ("animals", "mystery"),
        hint="the notes on 1 and 3 say opposite things. one of them has to be true.",
        answer="box 2. its note has to be false, so the cat's in there.",
    ),
    Item(
        "p-letter-code",
        "puzzle",
        "the shifted letter",
        "someone left a note. very mysterious. five letters.",
        "the note says 'ifmmp'. whoever wrote it swapped each letter "
        "for the next one in the alphabet. what did it say before?",
        "letter",
        ("words", "letters"),
        hint="the i used to be an h.",
        answer="hello.",
    ),
    Item(
        "p-lighthouse",
        "puzzle",
        "the lighthouse",
        "could watch that little light all night tbh.",
        "the lighthouse flashes every 6 seconds. how many flashes do you get in a minute?",
        "lighthouse",
        ("sea", "numbers", "night"),
        hint="in 30 seconds you'd see 5.",
        answer="10 flashes.",
    ),
    Item(
        "p-garden-rows",
        "puzzle",
        "the garden rows",
        "got a few more plants than i meant to.",
        "i've got 12 little plants. i want equal rows, with at least "
        "2 plants in each row and at least 2 rows. how many rows could i do?",
        "garden",
        ("growing", "numbers"),
        hint="2 rows of 6 works. you could turn that around too.",
        answer="2, 3, 4 or 6 rows. that's 6, 4, 3 or 2 plants in each.",
    ),
    Item(
        "p-moon-word",
        "puzzle",
        "backwards and forwards",
        "a little word that looks the same either way.",
        "what's another word for midday that reads the same backwards?",
        "moon",
        ("words",),
        hint="four letters. starts with n.",
        answer="noon.",
    ),
    Item(
        "p-map-turns",
        "puzzle",
        "three turns",
        "pretty sure we could've taken a shortcut.",
        "you're facing north. you take three lefts, each a quarter turn. "
        "which way are you facing now?",
        "map",
        ("maps",),
        hint="after two lefts you're facing south.",
        answer="east. could've just turned right.",
    ),
    Item(
        "p-cabin-lights",
        "puzzle",
        "the cabin switches",
        "three switches. really don't fancy doing the stairs twice.",
        "three switches downstairs, all off. one controls an old bulb upstairs "
        "that gets warm and stays warm for a bit. it's cold now. "
        "you can't see it from downstairs. how do you find the right switch "
        "with just one trip up?",
        "cabin",
        ("cozy", "mystery"),
        hint="a light can be off in two different ways.",
        answer="leave 1 on for a few minutes, then switch it off. turn 2 on and go up. "
        "if the light's on, it's 2. off but still giving off warmth, it's 1. "
        "off and cold, it's 3.",
    ),
)

STORIES: tuple[Item, ...] = (
    Item(
        "s-lights-lake",
        "story",
        "the lights across the lake",
        "that empty cabin across the lake lit up last night.",
        "by breakfast there were three theories and a casserole on the doorstep. "
        "turns out someone had bought the place and moved in late. "
        "word got round pretty fast. by dinner she had more casseroles than plates.",
        "cabin",
        ("mystery", "night", "cozy"),
    ),
    Item(
        "s-last-train",
        "story",
        "the last train's passenger",
        "someone finally got on at the stop nobody uses.",
        "a woman in a yellow coat got on the last train with an empty birdcage. "
        "at the river she opened the little door and whispered 'go on then.' "
        "she went back to her book. somewhere above the water, something chirped.",
        "train",
        ("trains", "night", "spooky"),
    ),
    Item(
        "s-cat-mayor",
        "story",
        "the cat who ran the street",
        "the ginger cat has opinions about bin day.",
        "every morning the ginger cat sits on the wall and checks on everyone. "
        "once the Lees put their bin out a day early. the cat sat on the lid "
        "until they wheeled it back in. now if we're unsure, we wait for him.",
        "cat",
        ("animals", "cozy"),
    ),
    Item(
        "s-wrong-letter",
        "story",
        "the letter for someone else",
        "a letter turned up forty years late.",
        "it was for someone we'd never heard of. inside it just said "
        "'hope you're enjoying the plums.' we'd lived here six months "
        "and hadn't seen a single plum tree. then spring came and the scruffy "
        "little tree behind the shed went white. by july we were giving bags away.",
        "letter",
        ("letters", "mystery", "growing"),
    ),
    Item(
        "s-lighthouse-keeper",
        "story",
        "the keeper's day off",
        "the lighthouse runs itself now. the old keeper still visits on tuesdays.",
        "he doesn't need to. the light is automatic, checked from a desk two towns away. "
        "but on tuesdays he climbs the stairs, wipes the glass, and writes one line in "
        "the log nobody reads: 'clear, mostly.' last week someone wrote back underneath: "
        "'thanks for keeping an eye on it.'",
        "lighthouse",
        ("sea", "cozy"),
    ),
    Item(
        "s-stopped-clock",
        "story",
        "the clock that stopped at four",
        "the station clock stopped at 4:12 and the town just went with it.",
        "it's been 4:12 at the station since march. now 'meet you at four-twelve' "
        "means 'meet you by the clock, whenever.' last week someone came to fix it. "
        "we talked him out of it over coffee.",
        "clock",
        ("time", "cozy"),
    ),
    Item(
        "s-moon-garden",
        "story",
        "the night garden",
        "someone's planting flowers in the park after dark. only white ones.",
        "every morning there's another little patch. by moonlight the whole path "
        "glows and smells like honey. the park keeper reckons he knows who's doing it. "
        "last night he left a watering can by the gate.",
        "moon",
        ("growing", "night", "mystery"),
    ),
    Item(
        "s-old-map",
        "story",
        "the map with an extra street",
        "the library's old map has a whole extra street.",
        "on the map there's a little lane between the bakery and the bank. "
        "these days there's just a brick wall. someone still sweeps the pavement "
        "right up to it, though. and on rainy days there are wet footprints "
        "coming out of the wall.",
        "map",
        ("maps", "mystery", "spooky"),
    ),
    Item(
        "s-spare-keys",
        "story",
        "the jar of keys",
        "there's a jar of forgotten keys at the hardware shop.",
        "once a year, Adeyemi puts the jar on the counter. last time a man "
        "spotted the spare key to his dad's old toolbox. he'd been looking "
        "for it for years. he came back the next day with the jar's new lid. "
        "apparently the toolbox had everything.",
        "jar",
        ("locks", "cozy"),
    ),
    Item(
        "s-garden-swap",
        "story",
        "the seed swap",
        "the seed swap had one rule: bring what grows well for you.",
        "tomatoes, mostly, and too many courgettes. then a child brought one envelope "
        "labelled 'mystery, grew in a crack.' it turned out to be a sunflower. by august "
        "there were sunflowers in cracks all over town.",
        "garden",
        ("growing", "cozy"),
    ),
)

CATALOGUE: dict[str, Item] = {item.id: item for item in (*PUZZLES, *STORIES)}
BY_KIND: dict[str, tuple[Item, ...]] = {"puzzle": PUZZLES, "story": STORIES}
