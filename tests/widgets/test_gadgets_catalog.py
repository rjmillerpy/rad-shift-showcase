"""RadShift's gadgets (app/widgets/gadgets_catalog.py). Used in a browser by e2e/test_gadgets.py."""

import re

import pytest

from app.widgets.gadgets_catalog import _FOLDER, GADGET_WIDGETS
from app.widgets.security import DATA_HOSTS, scan_widget_code

CODES = "\n".join(w["code"] for w in GADGET_WIDGETS)


def test_every_file_is_a_gadget():
    files = {p.stem for p in _FOLDER.glob("*.html")}
    assert files == {w["tags"][1] for w in GADGET_WIDGETS}


@pytest.mark.parametrize("widget", GADGET_WIDGETS, ids=lambda w: w["key"])
def test_each_passes_the_scan_with_nothing_flagged(widget):
    scan = scan_widget_code(widget["code"])
    assert (scan["score"], scan["issues"]) == (100, [])


def test_they_call_only_reviewed_hosts_and_every_reviewed_host_is_used():
    # Addresses are whole strings in the fetch call, so the scanner sees each one.
    assert len(re.findall(r"fetch\(", CODES)) == len(re.findall(r'fetch\("https://', CODES))
    assert set(re.findall(r'fetch\("https://([^/"]+)/', CODES)) == set(DATA_HOSTS)


def test_every_fetch_has_a_timeout():
    fetches = [line for line in CODES.splitlines() if 'fetch("https://' in line]
    assert fetches and all("inTime()" in line for line in fetches)


@pytest.mark.parametrize(
    "credit", ["Powered by CoinGecko", "Open-Meteo.com (CC BY 4.0)", "Frankfurter", "gold-api.com"]
)
def test_sources_are_credited(credit):
    assert credit in CODES
