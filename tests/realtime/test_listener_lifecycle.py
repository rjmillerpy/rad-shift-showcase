"""The listener thread starts once, restarts cleanly, and never runs twice."""

import threading
from types import SimpleNamespace

import pytest

from app.realtime import listener as listener_module


@pytest.fixture
def fresh(monkeypatch):
    """A listener on a pretend Postgres whose loop just waits to be stopped."""
    monkeypatch.setattr(
        listener_module, "engine", SimpleNamespace(dialect=SimpleNamespace(name="postgresql"))
    )
    running = []

    def run(self):
        running.append(threading.current_thread())
        self._stop.wait()

    monkeypatch.setattr(listener_module.Listener, "_run", run)
    made = listener_module.Listener()
    yield made, running
    made.stop()


def _alive(running):
    return [t for t in running if t.is_alive()]


def test_stop_then_start_at_once_leaves_one_listener(fresh):
    made, running = fresh
    assert made.start()
    made.stop()
    assert made.start()
    assert len(_alive(running)) == 1


def test_starts_at_the_same_moment_make_one_thread(fresh):
    made, running = fresh
    gate = threading.Barrier(8)

    def go():
        gate.wait()
        made.start()

    threads = [threading.Thread(target=go) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(_alive(running)) == 1
