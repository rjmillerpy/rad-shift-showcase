"""scripts/backup.py: retention, upload tiers, the restore comparison, and the
backup run end to end against a fake docker/aws/gpg boundary.

The real thing (dump of a live database, restore into a throwaway postgres,
a cut-off file, a missing table, a stale backup) is rehearsed by hand and in
deploy/backup/README.md; these pin the decisions."""

import datetime as dt
import json
import subprocess
from collections import Counter
from pathlib import Path

import pytest

from scripts import backup

NOW = dt.datetime(2026, 12, 20, 3, 30, tzinfo=dt.UTC)  # a Sunday


def days_ago(n: float) -> dt.datetime:
    return NOW - dt.timedelta(days=n)


# ------------------------------------------------------------------ naming


def test_names_round_trip_and_strangers_are_ignored():
    assert backup.stamp_of(backup.name_for(NOW)) == NOW.replace(microsecond=0)
    assert backup.stamp_of("radshift-notadate.dump") is None
    assert backup.stamp_of("before-integrity-2026-12-20.dump") is None
    assert backup.stamp_of("radshift-20261220T033000Z.json") is None


# --------------------------------------------------------------- retention


def test_the_last_week_is_kept_whole():
    nightly = [days_ago(n) for n in range(7)]
    assert backup.to_keep(nightly, NOW) == set(nightly)


def test_older_backups_thin_to_one_a_week_then_one_a_month():
    nightly = [days_ago(n) for n in range(400)]
    keep = backup.to_keep(nightly, NOW)
    older = sorted(s for s in keep if s < days_ago(7))
    weekly = [s for s in older if s >= NOW - dt.timedelta(weeks=8)]
    per_week = Counter(s.isocalendar()[:2] for s in weekly)
    # every week has one; a month's last backup may add a second to its week
    assert len(per_week) >= 7 and max(per_week.values()) <= 2
    monthly = [s for s in older if s < NOW - dt.timedelta(weeks=8)]
    assert len({(s.year, s.month) for s in monthly}) == len(monthly)  # one per month
    assert min(keep) >= NOW - dt.timedelta(days=366)
    assert len(keep) < 40


def test_the_newest_backup_is_kept_however_old():
    stale = [days_ago(500), days_ago(800)]
    assert days_ago(500) in backup.to_keep(stale, NOW)


# ------------------------------------------------------------------- tiers


@pytest.mark.parametrize(
    ("when", "tiers"),
    [
        (dt.datetime(2026, 12, 20, tzinfo=dt.UTC), ["daily", "weekly"]),  # Sunday
        (dt.datetime(2026, 12, 21, tzinfo=dt.UTC), ["daily"]),
        (dt.datetime(2027, 1, 1, tzinfo=dt.UTC), ["daily", "monthly"]),
        (dt.datetime(2028, 10, 1, tzinfo=dt.UTC), ["daily", "weekly", "monthly"]),  # Sunday the 1st
    ],
)
def test_upload_tiers(when, tiers):
    assert backup.tiers_for(when) == tiers


# ---------------------------------------------------------- restore checks


def test_matching_counts_pass_and_a_few_new_rows_are_tolerated():
    assert backup.compare_counts({"users": 26, "posts": 1000}, {"users": 26, "posts": 1004}) == []


def test_missing_tables_and_lost_rows_fail_in_plain_words():
    problems = backup.compare_counts(
        {"users": 26, "posts": 1000, "follows": 3}, {"users": 26, "posts": 700}
    )
    assert problems == [
        "table follows is missing",
        "table posts has 700 rows, the backup counted 1000",
    ]


# ------------------------------------------------------- backup end to end


class FakeBoundary:
    """docker exec (pg_dump, pg_restore -l, psql), gpg and aws s3 cp."""

    def __init__(self, dump: bytes = b"PGDMP fake dump", table_data: int = 3):
        self.dump, self.table_data, self.calls = dump, table_data, []

    def __call__(self, args, stdout=None, stderr=None, stdin=None, **_):
        self.calls.append(args)
        out = b""
        if "pg_dump" in " ".join(args):
            stdout.write(self.dump)
        elif "pg_restore" in args:
            out = b"".join(
                b"1; 0 0 TABLE DATA public t%d radshift\n" % i for i in range(self.table_data)
            )
        elif "json_object_agg" in " ".join(args):
            out = b'{"users": 26, "posts": 155}'
        elif "alembic_version" in " ".join(args):
            out = b"b5c6d7e8f9a0\n"
        elif args[0] == "gpg":
            Path(args[args.index("--output") + 1]).write_bytes(b"sealed")
        return subprocess.CompletedProcess(args, 0, out if stdout is subprocess.PIPE else None, b"")


def host(boundary, free=10 * 1024**3, now=NOW):
    return backup.Host(run=boundary, now=lambda: now, free_bytes=lambda _: free)


def test_a_backup_is_checked_counted_and_named(tmp_path):
    meta = backup.backup(host(FakeBoundary()), tmp_path, bucket="")
    (dump,) = tmp_path.glob("*.dump")
    assert dump.name == backup.name_for(NOW) and dump.read_bytes() == b"PGDMP fake dump"
    saved = json.loads(dump.with_suffix(".json").read_text())
    assert saved["counts"] == {"users": 26, "posts": 155} and saved["migration"] == "b5c6d7e8f9a0"
    assert saved["tables_with_data"] == 3 == meta["tables_with_data"]
    assert not list(tmp_path.glob("*.partial"))


def test_a_dump_without_table_data_is_refused_and_leaves_nothing(tmp_path):
    with pytest.raises(backup.BackupError, match="no table data"):
        backup.backup(host(FakeBoundary(table_data=0)), tmp_path, bucket="")
    assert list(tmp_path.iterdir()) == []


def test_a_nearly_full_disk_stops_the_backup_before_it_starts(tmp_path):
    boundary = FakeBoundary()
    with pytest.raises(backup.BackupError, match="2 GB"):
        backup.backup(host(boundary, free=1024**3), tmp_path, bucket="")
    assert boundary.calls == []


def test_uploads_are_encrypted_and_go_to_each_tier(tmp_path, monkeypatch):
    passphrase = tmp_path / "pass"
    passphrase.write_text("x")
    monkeypatch.setattr(backup, "PASSPHRASE_FILE", passphrase)
    boundary = FakeBoundary()
    meta = backup.backup(host(boundary), tmp_path / "b", bucket="bkt")
    uploads = [c[-1] for c in boundary.calls if c[:3] == ["aws", "s3", "cp"]]
    name = backup.name_for(NOW).removesuffix(".dump")
    assert uploads == [
        f"s3://bkt/daily/{name}.dump.gpg",
        f"s3://bkt/daily/{name}.json",
        f"s3://bkt/weekly/{name}.dump.gpg",
        f"s3://bkt/weekly/{name}.json",
    ]
    sent = [c[-2] for c in boundary.calls if c[:3] == ["aws", "s3", "cp"]]
    assert not any(s.endswith(".dump") for s in sent)  # never the unencrypted dump
    assert not list((tmp_path / "b").glob("*.gpg"))  # sealed copy cleaned up
    assert meta["uploaded_to"] == ["s3://bkt/daily/", "s3://bkt/weekly/"]


def test_without_a_passphrase_nothing_is_uploaded(tmp_path, monkeypatch):
    monkeypatch.setattr(backup, "PASSPHRASE_FILE", tmp_path / "absent")
    boundary = FakeBoundary()
    with pytest.raises(backup.BackupError, match="not uploading unencrypted"):
        backup.backup(host(boundary), tmp_path / "b", bucket="bkt")
    assert not [c for c in boundary.calls if c[0] == "aws"]


def test_pruning_keeps_the_plan_and_removes_the_rest(tmp_path):
    for n in range(30):
        stem = tmp_path / backup.name_for(days_ago(n)).removesuffix(".dump")
        stem.with_suffix(".dump").write_bytes(b"x")
        stem.with_suffix(".json").write_text("{}")
    (tmp_path / "before-integrity-2026-12-20.dump").write_bytes(b"hand-made")
    gone = backup.prune(host(FakeBoundary()), tmp_path)
    left = sorted(p.name for p in tmp_path.glob("radshift-*.dump"))
    assert len(left) + len(gone) == 30 and len(left) == len(
        backup.to_keep([days_ago(n) for n in range(30)], NOW)
    )
    assert (tmp_path / "before-integrity-2026-12-20.dump").exists()  # not ours to prune
    assert not [g for g in gone if (tmp_path / g).with_suffix(".json").exists()]


def test_a_failed_run_is_recorded_and_exits_non_zero(tmp_path, monkeypatch):
    monkeypatch.setattr(backup, "notify", lambda message: None)
    code = backup.main(["restore-check"], host=host(FakeBoundary()), folder=tmp_path)
    status = json.loads((tmp_path / "status.json").read_text())
    assert code == 1 and status["restore-check"]["ok"] is False
    assert "no backups" in status["restore-check"]["message"]
