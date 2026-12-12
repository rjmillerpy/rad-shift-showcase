"""The height reporter: one script, one message name, shared by both renderers."""

from app.widgets.size_reporter import SIZE_MESSAGE_TYPE, SIZE_REPORTER_JS


def test_the_script_posts_the_named_message_to_the_parent():
    assert f'"{SIZE_MESSAGE_TYPE}"' in SIZE_REPORTER_JS
    assert "window.parent.postMessage" in SIZE_REPORTER_JS


def test_it_measures_content_not_the_frame():
    # A body at height:100% would report the frame back and never shrink.
    assert "getBoundingClientRect" in SIZE_REPORTER_JS


def test_it_notices_a_details_panel_opening():
    assert 'addEventListener("toggle"' in SIZE_REPORTER_JS
