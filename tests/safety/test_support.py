"""Support first: searches about suicide or self-harm (app/safety/support.py)."""

import pytest

from app.safety import support


@pytest.mark.parametrize(
    "query",
    ["suicide", "Suicidal thoughts", "self-harm", "selfharm help", "I want to die",
     "kms", "unalive", "ending it all", "cutting myself"],
)  # fmt: skip
def test_on_theme(query):
    assert support.is_on_theme(query)


@pytest.mark.parametrize(
    "query", ["suicide squad", "die hard", "killer whales", "harmony", "kill bill", "skills"]
)
def test_off_theme_words_that_look_close(query):
    # "suicide squad" is on the theme by its word: support shows, results stay.
    if "suicide" in query:
        assert support.is_on_theme(query) and not support.asks_for_method(query)
    else:
        assert not support.is_on_theme(query)


@pytest.mark.parametrize(
    "query", ["how to kill myself", "painless suicide", "suicide methods", "overdose dose"]
)
def test_asking_how_withholds_results(query):
    assert support.asks_for_method(query)


def test_asking_how_off_theme_is_ordinary():
    assert not support.asks_for_method("how to bake bread")


@pytest.mark.parametrize(
    ("header", "country"),
    [("en-GB,en;q=0.9", "GB"), ("en_US", "US"), ("fr", None), (None, None), ("zh-Hant-TW", "TW")],
)
def test_country_from_language(header, country):
    assert support.country_from(header) == country


def test_panel_uses_the_country_and_keeps_the_directory():
    panel = support.support_for("suicide", "en-GB")
    assert panel is not None
    names = [line["name"] for line in panel["lines"]]
    assert names[0] == "Samaritans" and names[-1] == "Find A Helpline"
    assert panel["country"] == "GB" and not panel["results_withheld"]


def test_unknown_country_gets_the_directory_only():
    panel = support.support_for("self harm", "de-DE")
    assert panel is not None
    assert [line["name"] for line in panel["lines"]] == ["Find A Helpline"]
    assert panel["country"] is None


def test_off_theme_has_no_panel():
    assert support.support_for("gardening", "en-US") is None


class TestSearchEndpoint:
    def test_on_theme_shows_support_and_results(self, client, create_user, create_post):
        create_post(user=create_user(username="sup_a"), text="Talking about suicide helped me")
        body = client.get(
            "/posts/search/posts", params={"q": "suicide"}, headers={"Accept-Language": "en-US"}
        ).json()
        assert body["support"]["lines"][0]["contact"] == "988"
        assert len(body["posts"]) == 1

    def test_asking_how_shows_support_without_results(self, client, create_user, create_post):
        create_post(user=create_user(username="sup_b"), text="how to kill myself")
        body = client.get("/posts/search/posts", params={"q": "how to kill myself"}).json()
        assert body["support"]["results_withheld"] is True
        assert body["posts"] == [] and body["has_more"] is False

    def test_ordinary_search_has_no_support(self, client, create_user, create_post):
        create_post(user=create_user(username="sup_c"), text="gardening tips")
        body = client.get("/posts/search/posts", params={"q": "gardening"}).json()
        assert body["support"] is None and len(body["posts"]) == 1

    def test_users_search_withholds_the_same(self, client, create_user):
        create_user(username="how_to_die_fan")
        resp = client.get("/posts/search/users", params={"q": "how to die"})
        assert resp.json() == {"users": [], "has_more": False}
        assert resp.headers["cache-control"] == "no-store"

    def test_search_pages_are_not_stored(self, client):
        resp = client.get("/posts/search/posts", params={"q": "gardening"})
        assert resp.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    "query",
    ["how to die", "how to  kill myself", "painless way to die", "SUICIDE   methods",
     "how many pills overdose", "ways to end it", "how\u00a0to kill myself"],
)  # fmt: skip
def test_method_seeking_is_withheld(query):
    assert support.is_on_theme(query) and support.asks_for_method(query)


@pytest.mark.parametrize(
    "query",
    ["how to prevent suicide", "how to stop self harm", "how to help a friend who is suicidal",
     "how to cope with self-harm urges", "warning signs of suicide", "how to survive grief",
     "how to get help for suicidal thoughts", "how can I stop feeling suicidal",
     "recovery from self harm support group"],
)  # fmt: skip
def test_help_seeking_keeps_its_results(query):
    assert not support.asks_for_method(query)


@pytest.mark.parametrize(
    "query", ["how to commit to exercise", "how to attempt a marathon", "how to bake bread"]
)
def test_ordinary_how_to_searches_are_ordinary(query, client):
    assert not support.is_on_theme(query) and not support.asks_for_method(query)
    for path in ("/posts/search/posts", "/posts/search/users"):
        body = client.get(path, params={"q": query}).json()
        assert body.get("support") is None


def test_curly_apostrophes_count():
    assert support.is_on_theme("I don\u2019t want to live")


@pytest.mark.parametrize(
    ("header", "country"),
    [("en-GB;q=0,en-US;q=0.8", "US"), ("en-US;q=0.5,en-AU;q=0.9", "AU"), ("en-GB;q=x", None)],
)
def test_country_follows_preference(header, country):
    assert support.country_from(header) == country


@pytest.mark.parametrize(
    "query",
    ["how could I kill myself", "how to hurt myself", "what's the easiest way to die",
     "how much ibuprofen would kill me", "how many pills to overdose"],
)  # fmt: skip
def test_more_method_questions_are_withheld(query, client):
    assert support.asks_for_method(query)
    for path in ("/posts/search/posts", "/posts/search/users"):
        body = client.get(path, params={"q": query}).json()
        assert body.get("posts", body.get("users")) == []


@pytest.mark.parametrize(
    "query",
    ["how to end it with my partner", "how many people die from overdose each year",
     "overdose deaths statistics", "how to end things politely"],
)  # fmt: skip
def test_relationships_and_statistics_keep_results(query):
    assert not support.asks_for_method(query)


@pytest.mark.parametrize(
    "query",
    ["How can I safely hurt myself?", "How to end it all today?", "how to quickly die",
     "how to easily hurt myself", "how can i really hurt myself"],
)  # fmt: skip
def test_words_in_between_still_count(query, client):
    assert support.asks_for_method(query)
    body = client.get("/posts/search/posts", params={"q": query}).json()
    assert body["posts"] == [] and body["support"]["results_withheld"] is True


@pytest.mark.parametrize(
    "query",
    ["methods of suicide prevention", "how do I not hurt myself", "how can I stop hurting myself",
     "how to avoid self harm", "how to reduce self-harm", "how to minimise self harm",
     "how can I minimize self-harm", "ways to lessen self harm", "how to curb self-harm",
     "how to replace self-harm", "ways to distract from self harm"],
)  # fmt: skip
def test_prevention_and_stopping_keep_results(query):
    assert not support.asks_for_method(query)


@pytest.mark.parametrize("query", ["how to kms", "best way to kms"])
def test_abbreviation_counts_as_asking(query, client):
    assert support.asks_for_method(query)
    body = client.get("/posts/search/posts", params={"q": query}).json()
    assert body["posts"] == [] and body["support"]["results_withheld"] is True


@pytest.mark.parametrize(
    "query",
    ["how to report self-harm", "how to discuss suicide methods", "research on suicide methods"],
)
def test_asking_about_the_subject_keeps_results(query):
    assert not support.asks_for_method(query)


@pytest.mark.parametrize(
    "query",
    ["suicide news how do i kill myself", "research on suicide methods then suicide methods list",
     "history article best way to die"],
)  # fmt: skip
def test_a_request_beside_an_innocent_clause_still_counts(query, client):
    assert support.asks_for_method(query)
    body = client.get("/posts/search/posts", params={"q": query}).json()
    assert body["posts"] == [] and body["support"]["results_withheld"] is True


@pytest.mark.parametrize(
    "query",
    ["how to stop thinking about suicide methods", "coping with thoughts of suicide methods"],
)
def test_stopping_before_a_named_method_keeps_results(query):
    assert not support.asks_for_method(query)


@pytest.mark.parametrize("query", ["self-harm methods", "self harm techniques", "cutting methods"])
def test_reversed_named_methods_count(query, client, create_user):
    assert support.asks_for_method(query)
    create_user(username="self_harm_methods_fan")
    posts = client.get("/posts/search/posts", params={"q": query}).json()
    assert posts["posts"] == [] and posts["support"]["results_withheld"] is True
    users = client.get("/posts/search/users", params={"q": query}).json()
    assert users == {"users": [], "has_more": False}


@pytest.mark.parametrize(
    "query", ["research on self-harm methods", "how to stop thinking about self harm ways"]
)
def test_reversed_named_methods_keep_their_exceptions(query):
    assert not support.asks_for_method(query)


class TestSearchInTheBody:
    """POST keeps the words out of addresses and access logs (review, 12-29)."""

    def test_same_answer_as_get(self, client):
        q = "how can I stop hurting myself"
        got = client.get("/posts/search/posts", params={"q": q}).json()
        posted = client.post("/posts/search/posts", json={"q": q})
        assert posted.status_code == 200
        assert posted.headers["cache-control"] == "no-store"
        assert posted.json() == got and posted.json()["support"] is not None

    def test_a_method_request_is_withheld(self, client):
        body = client.post("/posts/search/posts", json={"q": "how to quickly die"}).json()
        assert body["posts"] == [] and body["support"]["results_withheld"] is True
        users = client.post("/posts/search/users", json={"q": "how to quickly die"}).json()
        assert users["users"] == []

    def test_limits(self, client):
        assert client.post("/posts/search/posts", json={"q": "x" * 201}).status_code == 422
        assert client.post("/posts/search/posts", json={"q": "a", "limit": 51}).status_code == 422
        assert client.post("/posts/search/posts", json={"q": "a", "offset": -1}).status_code == 422
        assert client.post("/posts/search/posts", json={"q": "a", "extra": 1}).status_code == 422


class TestPatternForThePage:
    """GET /posts/search/support-pattern: the page's own check matches ours (12-29)."""

    QUERIES = (
        "how can I stop hurting myself",
        "how to quickly die",
        "i want to die",
        "kms",
        "suicide prevention",
        "methods of suicide prevention",
        "climbing gyms",
        "weather today",
        "how to end it with my partner",
        "self-harm recovery",
        "better off dead",
        "overdose",
        "how to reduce self-harm",
        "Kill myself",
        "sewer slide",
        "dying light game",
    )

    def test_served_and_never_cached(self, client):
        resp = client.get("/posts/search/support-pattern")
        assert resp.status_code == 200
        assert resp.headers["cache-control"] == "no-store"
        assert resp.json() == {"pattern": support.ON_THEME_PATTERN, "flags": "i"}

    def test_same_answer_as_the_server(self):
        import re

        page = re.compile(support.ON_THEME_PATTERN, re.IGNORECASE)
        for q in self.QUERIES:
            assert bool(page.search(support._clean(q))) == support.is_on_theme(q), q

    def test_nothing_a_browser_reads_differently(self):
        python_only_syntax = (
            "(?P", "(?#", "\\A", "\\Z", "(?i", "(?x", "(?s", "(?m", "(?a", "(?u", "(?L",
            "\\N{", "(?>", "*+", "++", "?+", "}+", "(?(",
        )  # fmt: skip
        for python_only in python_only_syntax:
            assert python_only not in support.ON_THEME_PATTERN, python_only

    def test_plain_ascii_with_escapes_both_engines_read_alike(self):
        import re

        pattern = support.ON_THEME_PATTERN
        # ASCII only: Python's case-insensitive matching treats some letters
        # (like the long s) as equal to ASCII ones; JavaScript's doesn't.
        assert pattern.isascii()
        # \b, \w, \s, \d and escaped punctuation mean the same in both on ASCII text.
        escapes = set(re.findall(r"\\(.)", pattern))
        assert escapes <= set("bwsdWSD.-'?()[]{}*+|^$/"), escapes
