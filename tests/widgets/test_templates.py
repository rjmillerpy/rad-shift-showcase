"""Tests for app/widgets/templates.py — builtin template seeding."""

import pytest

from app.widgets.models import WidgetTemplate
from app.widgets.security import scan_widget_code
from app.widgets.templates import BUILTIN_TEMPLATES, seed_templates


class TestBuiltinTemplates:
    def test_builtin_list_is_non_empty(self):
        assert len(BUILTIN_TEMPLATES) >= 10

    def test_every_builtin_has_required_fields(self):
        required = {"name", "category", "language", "description", "starter_code"}
        for t in BUILTIN_TEMPLATES:
            missing = required - set(t.keys())
            assert not missing, f"template {t.get('name')!r} missing {missing}"


class TestSeedTemplates:
    def test_seeds_all_on_empty_db(self, db_session):
        added = seed_templates(db_session)
        assert added == len(BUILTIN_TEMPLATES)
        assert db_session.query(WidgetTemplate).count() == len(BUILTIN_TEMPLATES)

    def test_seeding_is_idempotent(self, db_session):
        first = seed_templates(db_session)
        second = seed_templates(db_session)
        assert first == len(BUILTIN_TEMPLATES)
        assert second == 0
        assert db_session.query(WidgetTemplate).count() == len(BUILTIN_TEMPLATES)


@pytest.mark.parametrize("template", BUILTIN_TEMPLATES, ids=lambda t: t["name"])
class TestEveryStarterWorksAsPublished:
    """Regression: most starters were HTML pages labelled as other languages, so
    publishing one ran "<!DOCTYPE html>" as JavaScript, C, SQL..."""

    def test_a_page_of_html_is_labelled_html(self, template):
        is_markup = template["starter_code"].lstrip().startswith("<")
        assert (template["language"] == "html") == is_markup

    def test_it_passes_the_security_scan_unchanged(self, template):
        assert scan_widget_code(template["starter_code"], template["starter_css"])["passed"]
