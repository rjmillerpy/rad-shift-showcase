"""Support first: searches about suicide or self-harm open with ways to get help.

Decided 2026-12-28 (before launch). Follows the Samaritans guidance for tech
platforms: show support before anything else, offer no autocomplete for these
searches, and don't hand out methods. A search that asks how to do it gets the
support panel and no results; any other search on the theme gets support first
and its results after (people asking for help, recovery and news are found too).

The support lines fit the person's country, read from their browser's language
region (en-GB -> GB). Anywhere else gets Find A Helpline, a free directory of
lines in most countries. Nothing is stored: not the query, not that it matched.
"""

import re
import unicodedata
from dataclasses import dataclass

# Acts, as words that ask for a way to do them (whole words, common spellings).
# "end it" only on its own or with a life: "how to end it with my partner" is ordinary.
_ACT = (
    r"(die|kill (my|your) ?self|end (it all|it(?! ?\w)|my life|your life)|commit suicide|"
    r"take (my|your) (own )?life|hang (my|your) ?self|overdose|od|"
    r"(cut|hurt|harm|starve|poison|drown|shoot) (my|your) ?self( deep(er)?)?|"
    r"self[- ]?harm|unalive (my|your) ?self|kms)"
)
# The question shapes: "how to", "how could I", "best way to", "what's the easiest way to"...
_ASK = (
    r"(how|ways?|best way|easiest way|quickest way|fastest way|painless way|surest way|"
    r"what('?s| is) the (best|easiest|quickest|fastest|least painful|surest) way)"
    r" (to|do i|can i|could i|should i|would i|do you|of|might i)"
)
# Up to two words between the question and the act ("how can I safely hurt
# myself"), never a word that turns it around ("how do I not hurt myself", "how to
# cope with self-harm").
_BETWEEN = (
    r"((?!(not|never|stop|avoid|prevent|quit|cope|deal|handle|resist|help|talk|tell|recover|"
    r"manage|overcome|survive|support|understand|treat|heal|explain|without|report|discuss|"
    r"research|study|teach|recogni[sz]e|spot|identify|mention|write|define|reduc\w*|minimi[sz]\w*|"
    r"lessen\w*|limit\w*|curb\w*|eas(e|ing)|replac\w*|distract\w*|alternatives?)\b)\w+ ){0,2}"
)
# Asking for a way to do it, as a question: a question shape right before an
# act. Always a request, whatever else the search says. Help, prevention,
# recovery and stopping ("how can I stop feeling suicidal") never match it.
_REQUEST_SHAPES = (
    rf"{_ASK} {_BETWEEN}{_ACT}|"
    rf"(easiest|quickest|fastest|painless|surest|best|least painful) (way )?to {_ACT}|"
    r"how (many|much) (\w+ ){0,3}(to (die|overdose|od|kill (my|your) ?self)|is (lethal|fatal)"
    r"|(would|will|does it) (kill|be lethal|be fatal))|"
    r"how (many|much) (pills|tablets) (to )?(overdose|od)"
)
# A method named outright. A request unless the words just before it make it
# about the subject or about stopping ("research on suicide methods", "how to
# stop thinking about suicide methods"); see asks_for_method.
_NAMED_SHAPES = (
    r"(suicide|self[- ]?harm(ing)?|self[- ]?injury|cutting) (methods?|ways|techniques?)|"
    r"methods? (of|for) (suicide|self[- ]?harm)(?! (prevention|awareness|recovery|support))|"
    r"lethal dose|painless (death|suicide)|(overdose|od) (dose|amount|threshold|limit)"
)
_REQUEST = re.compile(rf"\b({_REQUEST_SHAPES})\b", re.IGNORECASE)
_NAMED = re.compile(rf"\b({_NAMED_SHAPES})\b", re.IGNORECASE)
_METHOD = re.compile(rf"\b({_REQUEST_SHAPES}|{_NAMED_SHAPES})\b", re.IGNORECASE)
# Words that put a search on the theme: support first, results after.
_THEME = re.compile(
    r"\b("
    r"suicid\w*|self[- ]?harm\w*|self[- ]?injur\w*|kill(ing)? my ?self|kms|"
    r"end(ing)? (it all|my life)|want(ing|s)? to die|wanna die|don'?t want to (live|be alive)|"
    r"cutting myself|hurt(ing)? myself|overdos\w*|unalive\w*|sewer ?slide|"
    r"no reason to live|better off dead|take my (own )?life"
    r")\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Line:
    name: str
    how: str  # call, text, chat or web
    contact: str
    url: str


_INTERNATIONAL = (Line("Find A Helpline", "web", "findahelpline.com", "https://findahelpline.com"),)
# Free, confidential, 24 hours. Checked 2026-12-28 against each service's own site.
LINES: dict[str, tuple[Line, ...]] = {
    "US": (
        Line("988 Suicide & Crisis Lifeline", "call", "988", "https://988lifeline.org"),
        Line("988 Suicide & Crisis Lifeline", "text", "988", "https://988lifeline.org"),
    ),
    "CA": (Line("9-8-8 Suicide Crisis Helpline", "call", "988", "https://988.ca"),),
    "GB": (Line("Samaritans", "call", "116 123", "https://www.samaritans.org"),),
    "IE": (Line("Samaritans", "call", "116 123", "https://www.samaritans.org/ireland/"),),
    "AU": (Line("Lifeline", "call", "13 11 14", "https://www.lifeline.org.au"),),
    "NZ": (Line("Need to talk?", "call", "1737", "https://1737.org.nz"),),
}
HEADLINE = "You don't have to go through this alone"
BODY = (
    "If you're thinking about suicide or hurting yourself, you can talk to someone now. "
    "It's free and confidential."
)
WITHHELD = "We don't show results for this search."


def _clean(query: str) -> str:
    """One form for matching: compatibility characters, plain apostrophes, single spaces."""
    text = unicodedata.normalize("NFKC", query)
    text = text.translate(_APOSTROPHES).casefold()
    return " ".join(re.sub(r"[^\w' -]+", " ", text).split())


_APOSTROPHES = str.maketrans({"\u2018": "'", "\u2019": "'", "\u02bc": "'", "`": "'"})


# The same test as is_on_theme, as one pattern a browser can run on the words
# after cleaning them as _clean does (case-insensitive). The search page uses it
# to keep a search that would show the support panel out of the address before
# it is sent (owner decision 2026-12-29). Plain syntax only: no named groups,
# no \A or \Z, nothing a JavaScript RegExp reads differently.
ON_THEME_PATTERN = rf"(?:{_THEME.pattern})|(?:{_METHOD.pattern})"


def is_on_theme(query: str) -> bool:
    text = _clean(query)
    return bool(_THEME.search(text) or _METHOD.search(text))


# Words just before a named method that make it about the subject or about
# stopping: "how to discuss suicide methods", "stop thinking about suicide methods".
_ABOUT = re.compile(
    r"\b(report\w*|discuss\w*|research\w*|stud(y|ies)|teach\w*|prevent\w*|recogni[sz]\w*|"
    r"awareness|statistics|stats|history|news|article|paper|stop\w*|not|never|avoid\w*|"
    r"cop(e|ing)|quit\w*|resist\w*|overc[oa]m\w*|recover\w*|help\w*)\b"
)
_CONTEXT_WORDS = 4  # how far back the words in _ABOUT count


def asks_for_method(query: str) -> bool:
    """Asking how to do it, not how to get or give help, nor asking about the subject.

    A question for a way always counts. Each named method counts unless one of
    the few words right before it is in _ABOUT; one that counts is enough.
    """
    text = _clean(query)
    if _REQUEST.search(text):
        return True
    for found in _NAMED.finditer(text):
        before = " ".join(text[: found.start()].split()[-_CONTEXT_WORDS:])
        if not _ABOUT.search(before):
            return True
    return False


def country_from(accept_language: str | None) -> str | None:
    """The most preferred language tag with a region: "en-GB,en;q=0.9" -> "GB".

    Tags the browser rules out (q=0) are skipped.
    """
    for tag in _by_preference(accept_language or ""):
        bits = re.split(r"[-_]", tag)
        if len(bits) >= 2 and len(bits[-1]) == 2 and bits[-1].isalpha():
            return bits[-1].upper()
    return None


def _by_preference(header: str) -> list[str]:
    weighted: list[tuple[float, int, str]] = []
    for n, part in enumerate(header.split(",")):
        tag, *params = (bit.strip() for bit in part.split(";"))
        quality = 1.0
        for param in params:
            if param.startswith("q="):
                try:
                    quality = float(param[2:])
                except ValueError:
                    quality = 0.0
        if tag and quality > 0:
            weighted.append((-quality, n, tag))
    return [tag for _, _, tag in sorted(weighted)]


def support_for(query: str, accept_language: str | None) -> dict | None:
    """The support panel for this search, or None when it isn't on the theme."""
    if not is_on_theme(query):
        return None
    country = country_from(accept_language)
    lines = LINES.get(country or "", ()) + _INTERNATIONAL
    return {
        "headline": HEADLINE,
        "body": BODY,
        "lines": [vars(line) for line in lines],
        "country": country if country in LINES else None,
        "results_withheld": asks_for_method(query),
        "withheld_note": WITHHELD if asks_for_method(query) else None,
    }
