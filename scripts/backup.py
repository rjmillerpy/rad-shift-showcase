"""Nightly database backups, an off-machine copy, and a practised restore.

Run by systemd timers on the machine that hosts the database
(deploy/backup/install.sh), or by hand:

    python3 scripts/backup.py backup          # dump, check, copy off-machine, prune
    python3 scripts/backup.py restore-check   # restore the newest backup into a
                                              # throwaway database and compare it
    python3 scripts/backup.py restore-check --from-s3   # the same, from the
                                              # off-machine copy (a real recovery)
    python3 scripts/backup.py status

backup
  1. Refuse if the disk is nearly full (a half-written dump is worse than none).
  2. pg_dump -Fc from the database container into a temporary file.
  3. Check the dump: pg_restore can list it and it holds table data.
  4. Count every table's rows and note the migration version beside it
     (<name>.json), so a restore can be compared with what was dumped.
  5. Rename into place (never a partial file under a real name).
  6. If RADSHIFT_BACKUP_BUCKET is set: encrypt with gpg (AES-256, passphrase
     file) and upload to daily/, plus weekly/ on Sundays and monthly/ on the
     1st. The bucket expires each tier on its own schedule and the uploader
     may not delete (deploy/backup/README.md).
  7. Prune local copies: everything from the last 7 days, the newest of each
     of the last 8 weeks, the newest of each of the last 12 months.

restore-check
  Restores into a fresh postgres container with no ports and its data in
  memory, then fails unless: the restore had no errors, the migration
  version matches, every table dumped is there, and each table's rows match
  the counts taken at backup time (within a few rows written in the seconds
  between the dump and the count). Also fails if the newest backup is more
  than 36 hours old: a backup job that silently stopped is the usual way
  backups fail.

Every run writes status.json in the backup folder and, on failure, exits
non-zero and raises a desktop notification. Standard library only.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import secrets
import shutil
import subprocess  # nosec B404 - fixed argument lists, never a shell
import sys
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

DB_CONTAINER = os.environ.get("RADSHIFT_DB_CONTAINER", "radshift-db-1")
BACKUP_DIR = Path(
    os.environ.get("RADSHIFT_BACKUP_DIR", str(Path.home() / "radshift-backups" / "auto"))
)
BUCKET = os.environ.get("RADSHIFT_BACKUP_BUCKET", "")
PASSPHRASE_FILE = Path(
    os.environ.get(
        "RADSHIFT_BACKUP_PASSPHRASE_FILE",
        str(Path.home() / ".config" / "radshift" / "backup-passphrase"),
    )
)
RESTORE_IMAGE = os.environ.get("RADSHIFT_RESTORE_IMAGE", "postgres:16")
MIN_FREE_BYTES = 2 * 1024**3
MAX_AGE = dt.timedelta(hours=36)
PREFIX = "radshift-"
STAMP = "%Y%m%dT%H%M%SZ"

# All of a table's rows written in the seconds between the dump and the count.
COUNT_SLACK_ROWS = 5
COUNT_SLACK_SHARE = 0.01

COUNTS_SQL = (
    "SELECT json_object_agg(table_name, n) FROM ("
    " SELECT table_name, (xpath('/row/c/text()', query_to_xml("
    "  format('SELECT count(*) AS c FROM public.%I', table_name), false, true, '')))[1]::text::bigint AS n"
    " FROM information_schema.tables"
    " WHERE table_schema = 'public' AND table_type = 'BASE TABLE') t"
)
VERSION_SQL = "SELECT version_num FROM alembic_version"


class BackupError(Exception):
    """A check failed: the message says which, in plain words."""


Run = Callable[..., subprocess.CompletedProcess]


def run_command(args: Sequence[str], **kw) -> subprocess.CompletedProcess:
    """The one adapter to the outside (docker, aws, gpg)."""
    return subprocess.run(list(args), check=False, **kw)  # nosec B603 - fixed lists


# ---------------------------------------------------------------- pure parts


def name_for(when: dt.datetime) -> str:
    return f"{PREFIX}{when.strftime(STAMP)}.dump"


def stamp_of(name: str) -> dt.datetime | None:
    if not (name.startswith(PREFIX) and name.endswith(".dump")):
        return None
    try:
        raw = name[len(PREFIX) : -len(".dump")]
        return dt.datetime.strptime(raw, STAMP).replace(tzinfo=dt.UTC)
    except ValueError:
        return None


def to_keep(stamps: Iterable[dt.datetime], now: dt.datetime) -> set[dt.datetime]:
    """Last 7 days in full, then the newest per week (8 weeks) and per month (12)."""
    stamps = sorted(set(stamps), reverse=True)
    keep = {s for s in stamps if now - s <= dt.timedelta(days=7)}
    if stamps:
        keep.add(stamps[0])
    weeks: set[tuple[int, int]] = set()
    months: set[tuple[int, int]] = set()
    for s in stamps:  # newest first, so the first seen in a bucket is its newest
        week, month = s.isocalendar()[:2], (s.year, s.month)
        if now - s <= dt.timedelta(weeks=8) and week not in weeks:
            weeks.add(week)
            keep.add(s)
        if now - s <= dt.timedelta(days=366) and month not in months:
            months.add(month)
            keep.add(s)
    return keep


def tiers_for(when: dt.datetime) -> list[str]:
    """Which off-machine folders a backup made at `when` goes to."""
    tiers = ["daily"]
    if when.weekday() == 6:
        tiers.append("weekly")
    if when.day == 1:
        tiers.append("monthly")
    return tiers


def compare_counts(expected: dict[str, int], restored: dict[str, int]) -> list[str]:
    """Plain-language problems; empty when the restore matches the backup."""
    problems = [f"table {t} is missing" for t in sorted(set(expected) - set(restored))]
    for table in sorted(set(expected) & set(restored)):
        want, got = expected[table], restored[table]
        slack = max(COUNT_SLACK_ROWS, int(want * COUNT_SLACK_SHARE))
        if abs(want - got) > slack:
            problems.append(f"table {table} has {got} rows, the backup counted {want}")
    return problems


# ------------------------------------------------------------- with effects


@dataclass
class Host:
    run: Run = run_command
    now: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC)
    free_bytes: Callable[[Path], int] = lambda p: shutil.disk_usage(p).free
    notes: list[str] = field(default_factory=list)

    def must(self, args: Sequence[str], what: str, **kw) -> subprocess.CompletedProcess:
        kw.setdefault("stdout", subprocess.PIPE)
        done = self.run(args, stderr=subprocess.PIPE, **kw)
        if done.returncode != 0:
            err = (
                done.stderr.decode(errors="replace")
                if isinstance(done.stderr, bytes)
                else done.stderr
            )
            raise BackupError(f"{what} failed: {(err or '').strip()[-400:]}")
        return done

    def psql(self, container: str, sql: str, db: str | None = None) -> str:
        target = f'"{db}"' if db else '"$POSTGRES_DB"'
        script = f'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d {target} -Atc "$0"'
        out = self.must(["docker", "exec", container, "sh", "-c", script, sql], "a database query")
        return out.stdout.decode().strip()


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def backup(host: Host, folder: Path = BACKUP_DIR, bucket: str = BUCKET) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    if host.free_bytes(folder) < MIN_FREE_BYTES:
        raise BackupError("less than 2 GB free on the disk; not starting a backup")
    when = host.now()
    final = folder / name_for(when)
    partial = final.with_suffix(".partial")
    try:
        with partial.open("wb") as out:
            dump = 'pg_dump -Fc -U "$POSTGRES_USER" "$POSTGRES_DB"'
            host.must(["docker", "exec", DB_CONTAINER, "sh", "-c", dump], "pg_dump", stdout=out)
        with partial.open("rb") as inp:
            listing = host.must(
                ["docker", "exec", "-i", DB_CONTAINER, "pg_restore", "-l"],
                "reading the dump",
                stdin=inp,
            ).stdout.decode()
        tables_with_data = sum("TABLE DATA" in line for line in listing.splitlines())
        if tables_with_data == 0:
            raise BackupError("the dump holds no table data")
        counts = json.loads(host.psql(DB_CONTAINER, COUNTS_SQL) or "{}")
        meta = {
            "made_at": when.isoformat(),
            "migration": host.psql(DB_CONTAINER, VERSION_SQL),
            "tables_with_data": tables_with_data,
            "counts": counts,
            "bytes": partial.stat().st_size,
            "sha256": _sha256(partial),
        }
        partial.rename(final)
    finally:
        partial.unlink(missing_ok=True)
    final.with_suffix(".json").write_text(json.dumps(meta, indent=1, sort_keys=True))
    if bucket:
        upload(host, final, bucket, tiers_for(when))
        meta["uploaded_to"] = [f"s3://{bucket}/{t}/" for t in tiers_for(when)]
    meta["pruned"] = prune(host, folder)
    return meta


def upload(host: Host, dump: Path, bucket: str, tiers: list[str]) -> None:
    if not PASSPHRASE_FILE.exists():
        raise BackupError(f"no passphrase file at {PASSPHRASE_FILE}; not uploading unencrypted")
    sealed = dump.with_suffix(".dump.gpg")
    host.must(
        [
            "gpg", "--batch", "--yes", "--quiet", "--pinentry-mode", "loopback",
            "--passphrase-file", str(PASSPHRASE_FILE), "--symmetric", "--cipher-algo", "AES256",
            "--output", str(sealed), str(dump),
        ],
        "encrypting the backup",
    )  # fmt: skip
    try:
        for tier in tiers:
            for local in (sealed, dump.with_suffix(".json")):
                host.must(
                    ["aws", "s3", "cp", "--only-show-errors", "--sse", "AES256", str(local),
                     f"s3://{bucket}/{tier}/{local.name}"],
                    f"uploading {local.name} to {tier}",
                )  # fmt: skip
    finally:
        sealed.unlink(missing_ok=True)


def prune(host: Host, folder: Path) -> list[str]:
    dumps = {stamp_of(p.name): p for p in folder.glob(f"{PREFIX}*.dump")}
    dumps.pop(None, None)
    keep = to_keep(dumps, host.now())
    gone = []
    for stamp, path in sorted(dumps.items()):
        if stamp not in keep:
            path.unlink()
            path.with_suffix(".json").unlink(missing_ok=True)
            gone.append(path.name)
    return gone


def newest_local(folder: Path) -> Path:
    dumps = sorted(p for p in folder.glob(f"{PREFIX}*.dump") if stamp_of(p.name))
    if not dumps:
        raise BackupError(f"no backups in {folder}")
    return dumps[-1]


def fetch_newest_from_s3(host: Host, bucket: str, into: Path) -> Path:
    listing = host.must(
        [
            "aws",
            "s3api",
            "list-objects-v2",
            "--bucket",
            bucket,
            "--prefix",
            "daily/",
            "--output",
            "json",
        ],
        "listing the off-machine backups",
    ).stdout.decode()
    keys = sorted(
        o["Key"]
        for o in json.loads(listing or "{}").get("Contents", [])
        if o["Key"].endswith(".dump.gpg")
    )
    if not keys:
        raise BackupError(f"no backups in s3://{bucket}/daily/")
    key = keys[-1]
    sealed = into / Path(key).name
    dump = into / Path(key).name.removesuffix(".gpg")
    host.must(
        ["aws", "s3", "cp", "--only-show-errors", f"s3://{bucket}/{key}", str(sealed)],
        "downloading",
    )
    host.must(
        ["aws", "s3", "cp", "--only-show-errors", f"s3://{bucket}/{key.removesuffix('.dump.gpg')}.json",
         str(dump.with_suffix(".json"))],
        "downloading the counts",
    )  # fmt: skip
    host.must(
        ["gpg", "--batch", "--yes", "--quiet", "--pinentry-mode", "loopback", "--passphrase-file",
         str(PASSPHRASE_FILE), "--decrypt", "--output", str(dump), str(sealed)],
        "decrypting",
    )  # fmt: skip
    sealed.unlink()
    return dump


def restore_check(host: Host, dump: Path) -> dict:
    meta = json.loads(dump.with_suffix(".json").read_text())
    made = dt.datetime.fromisoformat(meta["made_at"])
    age = host.now() - made
    name = f"radshift-restore-check-{os.getpid()}"
    host.must(
        ["docker", "run", "-d", "--rm", "--name", name, "--network", "none",
         "-e", f"POSTGRES_PASSWORD={secrets.token_hex(16)}", "-e", "POSTGRES_USER=radshift",
         "-e", "POSTGRES_DB=restored", "--tmpfs", "/var/lib/postgresql/data", RESTORE_IMAGE],
        "starting a throwaway database",
    )  # fmt: skip
    try:
        for _ in range(60):
            if host.run(["docker", "exec", name, "pg_isready", "-U", "radshift", "-d", "restored"],
                        capture_output=True).returncode == 0:  # fmt: skip
                break
            time.sleep(1)
        else:
            raise BackupError("the throwaway database never became ready")
        time.sleep(2)  # the image restarts postgres once after its first-run setup
        with dump.open("rb") as inp:
            host.must(
                ["docker", "exec", "-i", name, "pg_restore", "--exit-on-error", "--no-owner",
                 "--no-privileges", "-U", "radshift", "-d", "restored"],
                "restoring",
                stdin=inp,
            )  # fmt: skip
        restored = json.loads(host.psql(name, COUNTS_SQL, db="restored") or "{}")
        version = host.psql(name, VERSION_SQL, db="restored")
    finally:
        host.run(["docker", "rm", "-f", name], capture_output=True)
    problems = compare_counts(meta["counts"], restored)
    if version != meta["migration"]:
        problems.append(f"migration {version}, the backup noted {meta['migration']}")
    if age > MAX_AGE:
        problems.append(f"the newest backup is {age.total_seconds() / 3600:.0f} hours old")
    if problems:
        raise BackupError("restore check: " + "; ".join(problems))
    return {
        "restored": dump.name,
        "tables": len(restored),
        "rows": sum(restored.values()),
        "migration": version,
        "backup_age_hours": round(age.total_seconds() / 3600, 1),
    }


def notify(message: str) -> None:
    """A desktop notification, and an alert that reaches a phone (scripts/ops_alert.py)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import ops_alert

        ops_alert.send(message, key="backups", level="error")
    except ImportError:
        pass
    if shutil.which("notify-send"):
        run_command(
            ["notify-send", "-u", "critical", "RadShift backups", message], capture_output=True
        )


def main(
    argv: Sequence[str] | None = None, host: Host | None = None, folder: Path = BACKUP_DIR
) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["backup", "restore-check", "status"])
    parser.add_argument("--from-s3", action="store_true", help="restore-check the off-machine copy")
    args = parser.parse_args(argv)
    host = host or Host()
    status_file = folder / "status.json"
    if args.command == "status":
        print(status_file.read_text() if status_file.exists() else "no runs yet")
        return 0
    started = host.now().isoformat()
    try:
        if args.command == "backup":
            result = backup(host, folder)
        elif args.from_s3:
            if not BUCKET:
                raise BackupError("RADSHIFT_BACKUP_BUCKET is not set")
            scratch = folder / "restore-check"
            scratch.mkdir(parents=True, exist_ok=True)
            dump = fetch_newest_from_s3(host, BUCKET, scratch)
            try:
                result = restore_check(host, dump)
            finally:
                dump.unlink(missing_ok=True)
                dump.with_suffix(".json").unlink(missing_ok=True)
        else:
            result = restore_check(host, newest_local(folder))
        ok, message = True, f"{args.command} ok"
    except BackupError as e:
        ok, message, result = False, str(e), {}
    record = {"command": args.command, "from_s3": args.from_s3, "started": started, "ok": ok,
              "message": message, **result}  # fmt: skip
    folder.mkdir(parents=True, exist_ok=True)
    previous = json.loads(status_file.read_text()) if status_file.exists() else {}
    previous[args.command + ("-s3" if args.from_s3 else "")] = record
    status_file.write_text(json.dumps(previous, indent=1, sort_keys=True))
    print(json.dumps(record, indent=1))
    if not ok:
        notify(message)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
