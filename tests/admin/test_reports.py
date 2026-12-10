"""Filing reports (app/admin/reports.py): every kind of target has its id column."""

import pytest

from app.admin.models import Report, ReportTarget
from app.admin.reports import TARGET_COLUMNS, file_report


def test_every_kind_of_report_has_a_column():
    assert set(TARGET_COLUMNS) == set(ReportTarget)


@pytest.mark.parametrize("target", [ReportTarget.PROFILE_PICTURE, ReportTarget.PROFILE_BANNER])
def test_profile_images_point_at_their_owner(target):
    assert TARGET_COLUMNS[target] is Report.reported_user_id


def test_a_second_report_from_the_same_reader_updates_the_first(create_user, db_session):
    owner, reader = create_user(username="owner"), create_user(username="reader")
    assert (
        file_report(ReportTarget.PROFILE_BANNER, owner.id, reader, "rude", db_session) == "created"
    )
    assert (
        file_report(ReportTarget.PROFILE_BANNER, owner.id, reader, "spam", db_session) == "updated"
    )
    (report,) = db_session.query(Report).all()
    assert (report.target_type, report.reason) == ("profile_banner", "spam")
