"""The data map (app/account/data_map.py) lists every link from a row to an account."""

import importlib
import pkgutil

import app
from app.account.data_map import PLACES, Action
from app.common.db import Base

for module in pkgutil.walk_packages(app.__path__, "app."):
    if "models" in module.name:
        importlib.import_module(module.name)


def _links_to_users() -> set[tuple[str, str]]:
    return {
        (table.name, fk.parent.name)
        for table in Base.metadata.tables.values()
        for fk in table.foreign_keys
        if fk.column.table.name == "users"
    }


def test_every_link_to_an_account_is_in_the_map():
    mapped = {(p.table, p.column) for p in PLACES}
    missing = _links_to_users() - mapped
    assert not missing, f"add these to app/account/data_map.py: {sorted(missing)}"


def test_the_map_names_only_real_links_once_each():
    named = [(p.table, p.column) for p in PLACES]
    assert len(named) == len(set(named))
    assert set(named) <= _links_to_users()


def test_detached_links_can_be_emptied():
    for place in PLACES:
        if place.action == Action.DETACH:
            assert Base.metadata.tables[place.table].c[place.column].nullable, place
