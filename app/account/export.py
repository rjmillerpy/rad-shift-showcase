"""A copy of a person's data: one JSON file per place in app/account/data_map.py
that holds their own rows, in a zip. Secrets (password hashes, sign-in tokens,
message keys and encrypted messages) are left out."""

import io
import json
import time
import zipfile
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.models import User
from app.common.db import Base
from app.common.hidden_rows import INCLUDE_REMOVED

from .data_map import SECRET_COLUMNS, places

README = """\
This is a copy of your RadShift data, made {made}.

account.json        your account and settings
<table>__<column>.json   your rows in each place we keep data, named after
                    the table and the column that links them to you

Each file is a list of rows. Times are Unix seconds unless they're written as
dates. Files you uploaded are listed by their address in posts.json and
account.json; open those addresses to download them.

Left out on purpose: your password, sign-in tokens, message encryption keys
and the encrypted text of private messages (we can't read those either).
"""


def _plain(value: Any) -> Any:
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, bytes):
        return None
    return value


def _rows(table: Any, where: Any, db: Session) -> list[dict[str, Any]]:
    columns = [c for c in table.columns if c.name not in SECRET_COLUMNS]
    query = select(*columns).where(where)
    result = db.execute(query, execution_options={INCLUDE_REMOVED: True})
    return [{key: _plain(value) for key, value in row._mapping.items()} for row in result]


def export_zip(user: User, db: Session) -> bytes:
    uid = int(user.id)
    users = Base.metadata.tables["users"]
    files: dict[str, Any] = {"account.json": _rows(users, users.c.id == uid, db)}
    for place in places():
        if place.export:
            table = Base.metadata.tables[place.table]
            rows = _rows(table, table.c[place.column] == uid, db)
            files[f"{place.table}__{place.column}.json"] = rows
    made = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("README.txt", README.format(made=made))
        for name, rows in files.items():
            archive.writestr(name, json.dumps(rows, indent=1, ensure_ascii=False, default=str))
    return buffer.getvalue()
