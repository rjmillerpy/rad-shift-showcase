"""The moderation log's hash chain (app/admin/chain.py)."""

import importlib.util
import pathlib
import time

from sqlalchemy import text

from app.admin import chain
from app.admin.models import AdminAction


def _log(db_session, admin, n, **extra):
    rows = []
    for i in range(n):
        row = AdminAction(
            admin_user_id=admin.id,
            action_type="remove_post",
            target_type="post",
            target_id=100 + i,
            reason=f"spam wave {i}",
            rule="spam",
            action_metadata={"note": "café", "n": i},
            unix_timestamp=int(time.time()) + i,
            **extra,
        )
        db_session.add(row)
        rows.append(row)
    db_session.commit()
    return rows


def test_each_record_hashes_the_one_before(db_session, create_user):
    admin = create_user(username="mod", is_admin=True)
    first, second, third = _log(db_session, admin, 3)
    assert first.prev_hash == chain.GENESIS
    assert second.prev_hash == first.entry_hash and third.prev_hash == second.entry_hash
    assert chain.verify(db_session) is None
    assert chain.head(db_session) == (3, third.entry_hash)


def test_records_added_one_at_a_time_continue_the_chain(db_session, create_user):
    admin = create_user(username="mod", is_admin=True)
    (first,) = _log(db_session, admin, 1)
    (second,) = _log(db_session, admin, 1)
    assert second.prev_hash == first.entry_hash
    assert chain.verify(db_session) is None


def test_editing_a_past_record_breaks_the_chain(db_session, create_user):
    admin = create_user(username="mod", is_admin=True)
    _, middle, _ = _log(db_session, admin, 3)
    db_session.execute(
        text("UPDATE admin_actions SET reason = 'nothing to see' WHERE id = :id"), {"id": middle.id}
    )
    db_session.commit()
    assert chain.verify(db_session) == middle.id


def test_deleting_a_past_record_breaks_the_chain(db_session, create_user):
    admin = create_user(username="mod", is_admin=True)
    _, middle, last = _log(db_session, admin, 3)
    db_session.execute(text("DELETE FROM admin_actions WHERE id = :id"), {"id": middle.id})
    db_session.commit()
    assert chain.verify(db_session) == last.id


def test_the_head_is_on_the_public_transparency_report(client, db_session, create_user):
    empty = client.get("/moderation/transparency").json()
    assert (empty["log_entries"], empty["log_head"]) == (0, chain.GENESIS)
    admin = create_user(username="mod", is_admin=True)
    *_, last = _log(db_session, admin, 2)
    report = client.get("/moderation/transparency").json()
    assert (report["log_entries"], report["log_head"]) == (2, last.entry_hash)


def test_the_migration_fills_old_records_exactly_as_the_app_would(db_session, create_user):
    path = next(pathlib.Path("alembic/versions").glob("a4b5c6d7e8f9_*.py"))
    spec = importlib.util.spec_from_file_location("chain_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    admin = create_user(username="mod", is_admin=True)
    (row,) = _log(db_session, admin, 1)
    fields = {name: getattr(row, name) for name in chain.FIELDS}
    assert migration.FIELDS == chain.FIELDS
    assert migration._hash(chain.GENESIS, fields) == row.entry_hash


def test_a_code_noted_earlier_can_be_checked_after_more_records(client, db_session, create_user):
    admin = create_user(username="mod", is_admin=True)
    _log(db_session, admin, 2)
    noted = client.get("/moderation/transparency").json()
    _log(db_session, admin, 3)
    later = client.get(f"/moderation/transparency/record/{noted['log_entries']}").json()
    assert later == {"number": 2, "code": noted["log_head"]}
    assert client.get("/moderation/transparency/record/6").status_code == 404
    assert client.get("/moderation/transparency/record/0").status_code == 404
