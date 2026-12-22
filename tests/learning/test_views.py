"""Tests for app/learning/views.py: every endpoint needs a signed-in person."""

import pytest

ENDPOINTS = [
    ("post", "/learning/cards"),
    ("delete", "/learning/cards/1"),
    ("get", "/learning/today"),
    ("post", "/learning/cards/1/answer"),
    ("get", "/learning/library"),
    ("post", "/learning/calls"),
    ("get", "/learning/calls"),
    ("post", "/learning/calls/1/settle"),
    ("delete", "/learning/calls/1"),
    ("get", "/learning/looking-back"),
    ("get", "/learning/settings"),
    ("put", "/learning/settings"),
    ("delete", "/learning/history"),
    ("post", "/learning/clubs"),
    ("get", "/learning/clubs"),
]


@pytest.mark.parametrize(("method", "path"), ENDPOINTS)
def test_signed_in_only(client, method, path):
    assert getattr(client, method)(path).status_code == 401
