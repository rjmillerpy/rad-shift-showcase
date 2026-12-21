"""Amble posts carry everything a feed shows (Phase C), with the free-form metadata cleaned."""

from app.amble.content.bindings import override_bindings
from app.amble.content.schema import EntityConfig
from app.amble.content.service import clean_post_metadata


def _shop(author: str) -> None:
    override_bindings(
        {
            "shop": EntityConfig.model_validate(
                {
                    "entity_id": "shop",
                    "binding": {"kind": "persistent-identity", "usernames": [author]},
                }
            )
        }
    )


def test_a_post_comes_with_the_feeds_counts_flags_and_media(
    client, create_user, create_post, auth_header, db_session
):
    _shop("maker")
    maker = create_user(username="maker")
    create_user(username="reader")
    post = create_post(user=maker, text="Fresh bread", metadata={"tags": ["bread"]})
    post.image_url = "https://example.com/bread.jpg"
    db_session.commit()
    reader = auth_header("reader")
    assert client.post(f"/posts/save/{post.id}", headers=reader).status_code in (200, 201)

    body = client.get("/amble/content/shop", headers=reader).json()

    got = body["posts"][0]
    assert got["saved_by_me"] is True and got["saves"] == 1
    assert got["is_me"] is False and got["automated"] is False
    assert got["image_url"] == "https://example.com/bread.jpg"
    assert got["image_urls"] == []  # a list, never null: the reader's schema needs one
    assert got["post_metadata"] == {"tags": ["bread"]}
    for key in ("shares", "laughs", "replies_count", "quotes_count", "laughed_by_me", "widget"):
        assert key in got


def test_the_author_sees_their_own_post_as_theirs(client, create_user, create_post, auth_header):
    _shop("maker")
    maker = create_user(username="maker")
    create_post(user=maker, text="Mine")
    got = client.get("/amble/content/shop", headers=auth_header("maker")).json()["posts"][0]
    assert got["is_me"] is True


class TestCleanPostMetadata:
    def test_keeps_the_known_keys_with_the_right_types(self):
        raw = {
            "tags": ["a", "b"],
            "tagged_users": ["ann"],
            "location": "Harbour Street",
            "source": {"platform": "rss", "name": "Blog", "url": None, "label": "via Blog"},
            "link_card": {
                "url": "https://x.test",
                "title": None,
                "image": None,
                "hostname": "x.test",
                "is_video": False,
            },
        }
        assert clean_post_metadata(raw) == raw

    def test_drops_nulls_wrong_types_and_unknown_keys(self):
        raw = {
            "tags": ["a", 3],
            "tagged_users": None,
            "location": None,
            "source": {"platform": "rss", "name": None, "label": "x"},
            "link_card": {"title": "no url"},
            "anything_else": {"x": 1},
        }
        assert clean_post_metadata(raw) == {}

    def test_is_empty_for_anything_that_is_not_a_dict(self):
        assert clean_post_metadata(None) == {}
        assert clean_post_metadata([]) == {}  # type: ignore[arg-type]
