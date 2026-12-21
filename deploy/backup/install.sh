#!/usr/bin/env bash
# Install (or update) the backup timers for this user (deploy/backup/README.md).
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
for f in backup.py ops_alert.py uptime.py; do
  install -D -m 0644 "$HERE/../../scripts/$f" "$HOME/.local/share/radshift/$f"
done
install -d -m 0700 "$HOME/.config/radshift"
ENV=$HOME/.config/radshift/backup.env
if [ -s "$HOME/.config/radshift/backup-bucket" ]; then
  { echo "RADSHIFT_BACKUP_BUCKET=$(cat "$HOME/.config/radshift/backup-bucket")"; echo "AWS_PROFILE=radshift-backup"; } > "$ENV"
else
  : > "$ENV"   # local backups only until setup_aws.sh has run
fi
chmod 600 "$ENV"
install -D -m 0644 -t "$HOME/.config/systemd/user" "$HERE"/radshift-*.service "$HERE"/radshift-*.timer \
  "$HERE"/../monitor/radshift-*.service "$HERE"/../monitor/radshift-*.timer
# Alerts reach a phone through Sentry (scripts/ops_alert.py): the DSN of the
# backend's Sentry project, put in ops.env once (deploy/backup/README.md).
[ -f "$HOME/.config/radshift/ops.env" ] || install -m 0600 /dev/null "$HOME/.config/radshift/ops.env"
systemctl --user daemon-reload
systemctl --user enable --now radshift-backup.timer radshift-restore-check.timer radshift-uptime.timer
systemctl --user list-timers 'radshift-*' --no-pager
