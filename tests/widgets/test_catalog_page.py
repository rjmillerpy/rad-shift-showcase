"""The page around a catalog widget (app/widgets/catalog_page.py)."""

from app.widgets.catalog_page import catalog_page


def test_the_title_is_escaped():
    page = catalog_page("Salt & <Pepper>", "<p>hi</p>")
    assert "<title>Salt &amp; &lt;Pepper&gt;</title>" in page
    assert "<Pepper>" not in page


def test_shared_code_comes_before_the_fragment():
    page = catalog_page("T", "<p>fragment</p>", css=".a{}", js="var shared;")
    assert page.index(".a{}") < page.index("var shared;") < page.index("<p>fragment</p>")
