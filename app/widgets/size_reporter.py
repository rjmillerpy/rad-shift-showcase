"""The script that reports a widget's content height to the page around it.

Read once at import. Rendered widgets get it with the SDK (views.py); the
quarantine review page gets it inline (sandbox.py), so the reviewer's window
grows to fit the same way the store's does.
"""

from pathlib import Path

SIZE_REPORTER_JS = (Path(__file__).parent / "size_reporter.js").read_text()
SIZE_MESSAGE_TYPE = "radshift:size"
