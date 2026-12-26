"""Under-18s and adults never share a group chat; someone who joined young may stay until 20."""

import time
from datetime import date

from app.groups.age_sweep import keep_ages_apart
from app.groups.ages import ages_clash, has_minor
from app.groups.constants import AGES_APART
from app.groups.janitor import tidy
from app.groups.models import GroupChat, GroupMember

DAY = 86_400


def _born(years: int, days_more: int = 0) -> date:
    """A birthdate that makes someone `years` old today, `days_more` days past their birthday."""
    t = date.today()
    try:
        anniversary = t.replace(year=t.year - years)
    except ValueError:  # 29 February
        anniversary = t.replace(year=t.year - years, day=28)
    return date.fromordinal(anniversary.toordinal() - days_more)


def _age(world, **years):
    for name, age in years.items():
        world.users[name].birthdate = _born(age, 10)
    world.db.commit()


def _link(world, who, chat):
    return world.do(who, "POST", f"/{chat}/links", json={})["links"][0]["token"]


def _member(world, chat, name):
    return world.db.query(GroupMember).filter_by(chat_id=chat, user_id=world.users[name].id).one()


def _follow(world, who, whom):
    world.client.post(f"/follow/{whom}", headers=world.heads[who])


def _status(world, chat, name):
    world.db.expire_all()
    return _member(world, chat, name).status


def test_an_under_18_cannot_join_a_chat_with_an_adult(world):
    _age(world, ann=30, ben=16, cyd=17)
    _follow(world, "ben", "ann")
    chat = world.chat("ann")
    invited = world.do("ann", "POST", f"/{chat}/invitations", json={"usernames": ["ben"]})
    assert invited["invited"] == []  # left out without a reason: that would tell ben's age
    token = _link(world, "ann", chat)
    got = world.do("ben", "POST", f"/join/{token}", 403, json={"rules_version": 1})
    assert got["detail"] == AGES_APART


def test_an_adult_cannot_join_a_chat_with_an_under_18(world):
    _age(world, ann=16, ben=17, cyd=25)
    _follow(world, "ben", "ann")
    chat = world.chat("ann", "ben")
    assert (
        world.do("ann", "POST", f"/{chat}/invitations", json={"usernames": ["cyd"]})["invited"]
        == []
    )
    token = _link(world, "ann", chat)
    world.do("cyd", "POST", f"/join/{token}", 403, json={"rules_version": 1})


def test_unknown_age_counts_as_an_adult(world):
    _age(world, ann=16)  # ben never gave a birthdate
    chat = world.chat("ann")
    token = _link(world, "ann", chat)
    world.do("ben", "POST", f"/join/{token}", 403, json={"rules_version": 1})


def test_under_18s_chat_together(world):
    _age(world, ann=15, ben=17)
    _follow(world, "ben", "ann")
    chat = world.chat("ann", "ben")
    assert _status(world, chat, "ben") == "active"
    assert has_minor(chat, world.db)


def test_joined_at_17_may_stay_until_20(world):
    _age(world, ann=16, ben=16, cyd=19)
    _follow(world, "ben", "ann")
    _follow(world, "cyd", "ann")
    chat = world.chat("ann", "ben")
    world.db.add(
        GroupMember(
            chat_id=chat, user_id=world.users["cyd"].id, role="member", status="active",
            joined_at=int(time.time()) - 2 * 365 * DAY, history=[[chat, 0, None]],
        )
    )  # fmt: skip
    world.db.commit()
    assert keep_ages_apart(world.db) == 0
    assert _status(world, chat, "cyd") == "active"
    _age(world, dee=14)
    _follow(world, "dee", "ann")
    world.do("dee", "POST", f"/join/{_link(world, 'ann', chat)}", json={"rules_version": 1})


def test_turning_20_means_leaving_and_the_under_18s_keep_the_chat(world):
    _age(world, ann=16)
    chat = world.chat("ann")
    world.users["ben"].birthdate = _born(20, 1)  # turned 20 yesterday
    world.db.add(
        GroupMember(
            chat_id=chat, user_id=world.users["ben"].id, role="member", status="active",
            joined_at=int(time.time()) - 3 * 365 * DAY, history=[[chat, 0, None]],
        )
    )  # fmt: skip
    world.db.commit()
    tidy(world.db)  # the hourly janitor
    assert _status(world, chat, "ben") == "left"
    assert _status(world, chat, "ann") == "active"


def test_an_owner_who_ages_out_hands_the_chat_on(world):
    world.users["ann"].birthdate = _born(20, 1)
    world.db.commit()
    chat = world.chat("ann")
    _member(world, chat, "ann").joined_at = int(time.time()) - 3 * 365 * DAY
    world.db.add(
        GroupMember(
            chat_id=chat, user_id=world.users["ben"].id, role="member", status="active",
            joined_at=int(time.time()), history=[[chat, 0, None]],
        )
    )  # fmt: skip
    world.users["ben"].birthdate = _born(15, 10)
    world.db.commit()
    keep_ages_apart(world.db)
    world.db.expire_all()
    assert (_member(world, chat, "ann").status, _member(world, chat, "ben").role) == (
        "left",
        "owner",
    )
    assert world.db.get(GroupChat, chat).ended_at is None


def test_a_chat_that_mixed_ages_before_the_rule_loses_its_under_18s(world):
    _age(world, ann=40, cyd=33)
    chat = world.chat("ann", "cyd")
    world.db.add(
        GroupMember(
            chat_id=chat, user_id=world.users["ben"].id, role="member", status="active",
            joined_at=int(time.time()) - 30 * DAY, history=[[chat, 0, None]],
        )
    )  # fmt: skip
    _age(world, ben=16)
    assert keep_ages_apart(world.db) == 1
    assert [_status(world, chat, n) for n in ("ann", "ben", "cyd")] == ["active", "left", "active"]


def test_coming_back_to_a_revived_chat_keeps_the_day_you_first_joined(world):
    _age(world, ann=16)
    world.users["ben"].birthdate = _born(19, 10)
    world.db.commit()
    chat = world.chat("ann")
    two_years_ago = int(time.time()) - 2 * 365 * DAY
    assert ages_clash(world.users["ben"], chat, world.db)  # joining fresh at 19: no
    assert not ages_clash(world.users["ben"], chat, world.db, two_years_ago)  # joined at 17: yes
