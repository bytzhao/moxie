#!/bin/bash
# Installs Moxie on this Mac, or updates it, from the last commit on the current branch.
# Safe to re-run: the database is backed up first and never replaced.
#
# Everything lives in ~/Moxie, because macOS blocks background programs from ~/Documents:
#   app/      the code (replaced on every install)
#   venv/     its Python packages
#   data/     moxie.db, the real vocabulary profile
#   backups/  one copy per day, the newest 30 kept
#   logs/     moxie.log
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
HOME_DIR="$HOME/Moxie"
DB="$HOME_DIR/data/moxie.db"
AGENTS="$HOME/Library/LaunchAgents"
URL="http://127.0.0.1:8000"

mkdir -p "$HOME_DIR"/{data,backups,logs} "$AGENTS"
chmod 700 "$HOME_DIR"

echo "Installing $(git -C "$REPO" log -1 --format='%h %s')"
if [ -n "$(git -C "$REPO" status --porcelain --untracked-files=no)" ]; then
  echo "Note: uncommitted changes are not included."
fi

# --- code and packages, prepared while the old version keeps running
rm -rf "$HOME_DIR/app.new"
mkdir "$HOME_DIR/app.new"
git -C "$REPO" archive HEAD backend data frontend deploy requirements.txt | tar -x -C "$HOME_DIR/app.new"
[ -x "$HOME_DIR/venv/bin/python" ] || python3.14 -m venv "$HOME_DIR/venv"
"$HOME_DIR/venv/bin/python" -m pip install --quiet --disable-pip-version-check -r "$HOME_DIR/app.new/requirements.txt"

# --- database: the first install starts from the repo's copy
if [ -f "$DB" ]; then
  /bin/bash "$HOME_DIR/app.new/deploy/backup.sh" before-install
elif [ -f "$REPO/data/moxie.db" ]; then
  sqlite3 "$REPO/data/moxie.db" ".backup '$DB'"
  echo "Copied the vocabulary profile to $DB"
else
  echo "No database found. Run 'python -m data.seed' in the repo first." >&2
  exit 1
fi

# --- background jobs
write_agent() {  # label, then the plist entries specific to it
  cat > "$AGENTS/$1.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$1</string>
  <key>StandardOutPath</key><string>$HOME_DIR/logs/moxie.log</string>
  <key>StandardErrorPath</key><string>$HOME_DIR/logs/moxie.log</string>
$2
</dict></plist>
PLIST
  plutil -lint -s "$AGENTS/$1.plist"
}

stop_agent() {
  launchctl bootout "gui/$UID/$1" 2>/dev/null || true
  # bootout returns before the job is gone
  for _ in $(seq 50); do
    launchctl print "gui/$UID/$1" >/dev/null 2>&1 || return 0
    sleep 0.2
  done
}

# the server: starts at login, restarts if it crashes, reachable from this Mac only
write_agent com.moxie.server "
  <key>ProgramArguments</key><array>
    <string>$HOME_DIR/venv/bin/python</string>
    <string>-m</string><string>uvicorn</string><string>backend.main:moxie</string>
    <string>--host</string><string>127.0.0.1</string>
    <string>--port</string><string>8000</string>
  </array>
  <key>WorkingDirectory</key><string>$HOME_DIR/app</string>
  <key>EnvironmentVariables</key><dict>
    <key>MOXIE_DB</key><string>$DB</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>"

# the daily backup: if the Mac is asleep at 4:00, it runs on wake
write_agent com.moxie.backup "
  <key>ProgramArguments</key><array>
    <string>/bin/bash</string><string>$HOME_DIR/app/deploy/backup.sh</string>
  </array>
  <key>StartCalendarInterval</key><dict>
    <key>Hour</key><integer>4</integer><key>Minute</key><integer>0</integer>
  </dict>"

stop_agent com.moxie.server
stop_agent com.moxie.backup
if lsof -nP -iTCP:8000 -sTCP:LISTEN >/dev/null; then
  echo "Port 8000 is in use by another program. Stop it, then run this again." >&2
  exit 1
fi
rm -rf "$HOME_DIR/app"
mv "$HOME_DIR/app.new" "$HOME_DIR/app"
launchctl bootstrap "gui/$UID" "$AGENTS/com.moxie.server.plist"
launchctl bootstrap "gui/$UID" "$AGENTS/com.moxie.backup.plist"

for _ in $(seq 60); do
  if curl -fs "$URL/api/health" >/dev/null; then
    echo "Moxie is running at $URL"
    exit 0
  fi
  sleep 0.5
done
echo "Moxie didn't start. See $HOME_DIR/logs/moxie.log" >&2
exit 1
