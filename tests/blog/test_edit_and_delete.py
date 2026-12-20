"""Authors changing and deleting their own blog posts."""

from app.blog.schema import BlogCreateRequest
from app.blog.service import create_blog_post


def _blog(user, db):
    body = BlogCreateRequest(title="Hello", content_html="<p>hi</p>", is_draft=False)
    return create_blog_post(user, body, db)


def test_it_disappears_and_its_address_is_not_reused(client, create_user, auth_header, db_session):
    user = create_user(username="blogger")
    headers = auth_header("blogger")
    blog = _blog(user, db_session)
    assert client.delete(f"/blog/{blog.id}", headers=headers).status_code == 200
    assert client.get(f"/blog/slug/{blog.slug}", headers=headers).status_code == 404
    assert client.get("/blog/list").json()["posts"] == []
    assert client.delete(f"/blog/{blog.id}", headers=headers).status_code == 404
    assert _blog(user, db_session).slug == "hello-2"


def test_only_by_its_author(client, create_user, auth_header, db_session):
    blog = _blog(create_user(username="writer"), db_session)
    create_user(username="other")
    assert client.delete(f"/blog/{blog.id}", headers=auth_header("other")).status_code == 403
    assert client.delete(f"/blog/{blog.id}").status_code == 401
    assert client.get(f"/blog/slug/{blog.slug}").status_code == 200


def test_publishing_a_draft_by_editing_it(client, create_user, auth_header, db_session):
    user = create_user(username="drafter")
    draft = create_blog_post(
        user, BlogCreateRequest(title="Soon", content_html="<p>hi</p>", is_draft=True), db_session
    )
    assert client.get(f"/blog/slug/{draft.slug}").status_code == 404
    client.put(f"/blog/{draft.id}", json={"is_draft": False}, headers=auth_header("drafter"))
    shown = client.get(f"/blog/slug/{draft.slug}").json()["blog_post"]
    assert shown["is_published"] and not shown["is_draft"] and shown["published_at"]


def test_null_clears_what_may_be_empty_and_nothing_else(
    client, create_user, auth_header, db_session
):
    blog = _blog(create_user(username="clearer"), db_session)
    headers = auth_header("clearer")
    url = f"/blog/{blog.id}"
    client.put(
        url, json={"category": "tea", "featured_image_url": "https://a/b.png"}, headers=headers
    )
    body = {
        "category": None,
        "featured_image_url": None,
        "og_image": None,
        "seo_title": None,
        "title": None,
    }
    shown = client.put(url, json=body, headers=headers).json()["blog_post"]
    assert shown["category"] is shown["featured_image_url"] is shown["og_image"] is None
    assert shown["title"] == shown["seo_title"] == "Hello"
