"""prepare_db builds a fresh database from the models it imports, then stamps
Alembic at head: a models file it forgets leaves those tables missing while
the database claims to be up to date (Phase 4's picks and group tables were)."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_every_module_with_tables_is_imported_by_prepare_db():
    script = (ROOT / "scripts" / "prepare_db.py").read_text()
    imported = set(re.findall(r"^import (app\.[\w.]+)", script, re.MULTILINE))
    with_tables = {
        ".".join(path.relative_to(ROOT).with_suffix("").parts)
        for path in (ROOT / "app").rglob("*.py")
        if "__tablename__" in path.read_text()
    }
    assert with_tables - imported == set()
