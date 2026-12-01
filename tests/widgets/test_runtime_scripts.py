"""The CDN scripts widget runtimes load (app/widgets/runtime_scripts.py)."""

import re
from pathlib import Path

import pytest

from app.widgets import runtime_scripts
from app.widgets.runtime_scripts import RuntimeScript

SCRIPTS = {n: s for n, s in vars(runtime_scripts).items() if isinstance(s, RuntimeScript)}
WIDGETS = Path(runtime_scripts.__file__).parent


@pytest.mark.parametrize("script", SCRIPTS.values(), ids=SCRIPTS.keys())
def test_every_script_has_an_exact_version_and_a_sha384(script):
    assert re.search(r"[@/]v?\d+\.\d+\.\d+/", script.url)
    assert re.fullmatch(r"sha384-[A-Za-z0-9+/]{64}", script.integrity)
    # The hash of an empty file: what a failed download gives.
    assert not script.integrity.startswith("sha384-OLBgp1Gsljh")
    assert 'crossorigin="anonymous"' in script.tag


def test_no_compiler_loads_a_script_any_other_way():
    for path in WIDGETS.glob("compiler*.py"):
        assert "https://" not in path.read_text(), path.name
