"""Every models module is imported by the scripts that build the schema.

prepare_db.py (run by the container on start) and alembic/env.py list the
models modules by hand. A module missing there breaks the deploy once
another table points at it (2026-12-12: stories, referenced by reports).
"""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MODULES = sorted(
    ".".join(path.relative_to(ROOT).with_suffix("").parts)
    for path in (ROOT / "app").rglob("models.py")
    if path.stat().st_size > 0
)


@pytest.mark.parametrize("script", ["scripts/prepare_db.py", "alembic/env.py"])
@pytest.mark.parametrize("module", MODULES)
def test_imported(script, module):
    text = (ROOT / script).read_text()
    assert f"import {module}" in text or f"from {module} import" in text
