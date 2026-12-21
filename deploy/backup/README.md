# Database backups

The live database is backed up every night and a backup is restored and compared
every week, on the machine that runs it. Code: `scripts/backup.py`.

| What | When | Where |
|---|---|---|
| Backup (pg_dump, checked, counted) | nightly 03:30 (catches up if the machine was off) | `~/radshift-backups/auto/` |
| Off-machine copy, encrypted before upload | with each backup, once `setup_aws.sh` has run | `s3://<bucket>/daily/`, `weekly/` (Sundays), `monthly/` (1st) |
| Restore check | Sundays 05:00 | a throwaway postgres container, from S3 when set up |

Kept: on this machine, every backup from the last 7 days, then the newest of each
of the last 8 weeks and the newest of each of the last 12 months. In S3, daily
copies 35 days, weekly 100, monthly 400; an overwritten or deleted copy stays
30 days more (versioning). The uploader can't delete anything.

A failure exits non-zero, raises a desktop notification, sends an alert to
Sentry (which emails the owner; `RADSHIFT_ALERT_DSN` in
`~/.config/radshift/ops.env`) and is recorded in
`~/radshift-backups/auto/status.json`.

Every 2 minutes `scripts/uptime.py` (radshift-uptime.timer) checks the live
API and website, the containers' health, that the last backup succeeded within
36 hours, and that 3 GB of disk is free; two failures in a row send one alert,
and recovery sends another. Check by hand:

    python3 ~/.local/share/radshift/backup.py status
    systemctl --user list-timers 'radshift-*'
    journalctl --user -u radshift-backup -u radshift-restore-check -n 50

## Settings

Read by the timers from `~/.config/radshift/backup.env` and `ops.env` (not the
app's `.env`); every one has a working default except the two that switch a
feature on.

| Setting | Default | What |
|---|---|---|
| `RADSHIFT_BACKUP_BUCKET` | empty: local only | S3 bucket for off-machine copies (setup_aws.sh) |
| `RADSHIFT_BACKUP_PASSPHRASE_FILE` | `~/.config/radshift/backup-passphrase` | gpg passphrase for uploads |
| `RADSHIFT_BACKUP_DIR` | `~/radshift-backups/auto` | local backups and status.json |
| `RADSHIFT_DB_CONTAINER` | `radshift-db-1` | the live database container |
| `RADSHIFT_RESTORE_IMAGE` | `postgres:16` | image for the throwaway restore |
| `RADSHIFT_ALERT_DSN` | empty: desktop only | the backend's Sentry DSN; alerts become Sentry issues |
| `RADSHIFT_ALERT_ENVIRONMENT` | `local` | Sentry environment on alerts |
| `RADSHIFT_UPTIME_API`, `RADSHIFT_UPTIME_WEB` | `127.0.0.1:5000/health`, `127.0.0.1:3000/api/health` | what uptime checks |
| `RADSHIFT_UPTIME_STATE` | `~/.local/state/radshift/uptime.json` | uptime's memory of failures |

## Set up

    bash deploy/backup/setup_aws.sh   # once, with an admin AWS sign-in
    bash deploy/backup/install.sh     # again after changing scripts/backup.py
    loginctl enable-linger $USER      # so the timers run while logged out

## Recover the database

1. Pick the backup. Newest local: `ls ~/radshift-backups/auto/`. From S3 (the
   laptop is gone): `aws s3 ls s3://<bucket>/daily/`, then download the
   `.dump.gpg` and its `.json`.
2. Get the passphrase if it isn't in `~/.config/radshift/backup-passphrase`:
   `aws ssm get-parameter --name /radshift/backup/passphrase --with-decryption --query Parameter.Value --output text`
3. Decrypt: `gpg --batch --pinentry-mode loopback --passphrase-file <file> -d -o backup.dump backup.dump.gpg`
4. Rehearse first: `python3 scripts/backup.py restore-check` with
   `RADSHIFT_BACKUP_DIR` set to the folder holding `backup.dump` and its `.json`
   (renamed to `radshift-<stamp>.dump`/`.json`). It must pass.
5. Stop the backend, then restore into the live database:
   `docker exec -i radshift-db-1 sh -c 'pg_restore --clean --if-exists --no-owner -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < backup.dump`
6. Start the backend; it runs any newer migrations on start. Check the site.

Measured 2026-12-20: backup about 1 s (300 KB), restore check 6 s, 62 tables.
