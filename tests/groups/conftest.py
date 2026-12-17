"""People with accounts, and shortcuts for putting them in a chat together."""

import pytest

from app.groups.models import GroupMember


class World:
    def __init__(self, client, create_user, auth_header, db_session):
        self.client, self.db = client, db_session
        self._create, self._header = create_user, auth_header
        self.users, self.heads = {}, {}

    def person(self, *names, **fields):
        for name in names:
            self.users[name] = self._create(username=name, **fields)
            self.heads[name] = self._header(name)

    def do(self, who, method, path, expect=200, **kwargs):
        resp = self.client.request(method, f"/groups{path}", headers=self.heads[who], **kwargs)
        assert resp.status_code == expect, f"{resp.status_code}: {resp.text}"
        return resp.json()

    def invitation(self, who, chat_id):
        found = self.do(who, "GET", "")["invitations"]
        return next((i for i in found if i["chat_id"] == chat_id), None)

    def accept(self, who, chat_id, expect=200, **body):
        inv = self.invitation(who, chat_id)
        body = {"rules_version": inv["rules_version"], **body}
        return self.do(who, "POST", f"/invitations/{inv['id']}/accept", expect, json=body)

    def chat(self, owner, *others, rules=()):
        """A chat that `owner` started and everyone else accepted an invite to."""
        chat = self.do(
            owner, "POST", "",
            json={"name": "pier", "rules": list(rules), "usernames": list(others)},
        )  # fmt: skip
        for name in others:
            self.accept(name, chat["id"])
        return chat["id"]

    def crowd(self, chat_id, count):
        """Fill a chat quickly, straight in the database."""
        names = [f"m{i}" for i in range(count)]
        self.person(*names)
        for name in names:
            self.db.add(
                GroupMember(
                    chat_id=chat_id, user_id=self.users[name].id, role="member", status="active",
                    joined_at=1, history=[[chat_id, 0, None]],
                )
            )  # fmt: skip
        self.db.commit()
        return names

    def say(self, who, chat_id, text, expect=200, **data):
        sent = self.do(who, "POST", f"/{chat_id}/messages", expect, data={"text": text, **data})
        return sent.get("id")

    def read(self, who, chat_id):
        return self.do(who, "GET", f"/{chat_id}/messages")["messages"]

    def texts(self, who, chat_id):
        return [m["text"] for m in self.read(who, chat_id) if m["kind"] != "system"]

    def make_admin(self, owner, chat_id, name):
        self.do(owner, "PUT", f"/{chat_id}/members/{name}/role", json={"role": "admin"})


@pytest.fixture()
def world(client, create_user, auth_header, db_session):
    made = World(client, create_user, auth_header, db_session)
    made.person("ann", "ben", "cyd", "dee")
    return made
