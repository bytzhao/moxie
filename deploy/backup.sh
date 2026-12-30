#!/bin/bash
# Copies the live database to ~/Moxie/backups. Keeps the newest 30 daily copies.
# To restore: stop the server, copy a backup over ~/Moxie/data/moxie.db, start it again
# (see docs/DEPLOY.md).
set -euo pipefail

HOME_DIR="$HOME/Moxie"
NAME="${1:-$(date +%Y-%m-%d)}"

# .backup is safe while the server is running; write aside first so a crash leaves no bad copy
sqlite3 "$HOME_DIR/data/moxie.db" ".timeout 10000" ".backup '$HOME_DIR/backups/$NAME.tmp'"
mv "$HOME_DIR/backups/$NAME.tmp" "$HOME_DIR/backups/$NAME.db"

ls -1 "$HOME_DIR/backups" | grep -E '^[0-9]{4}-[0-9]{2}-[0-9]{2}\.db$' | sort -r | tail -n +31 |
  while read -r old; do rm "$HOME_DIR/backups/$old"; done
