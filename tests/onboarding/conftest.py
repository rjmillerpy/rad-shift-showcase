import pytest

from app.onboarding import service


@pytest.fixture(autouse=True)
def _fresh_topic_list():
    """Each test counts topics from its own posts, not a list cached by an earlier one."""
    service._topics_cache.clear()
    yield
    service._topics_cache.clear()
