# Running Moxie

Moxie runs in the background on my Mac and is reachable from my own devices through [Tailscale](https://tailscale.com). It has no login, so it must never be exposed to the public internet: use `tailscale serve`, never `tailscale funnel`.

```
phone ── Tailscale (private, HTTPS) ──> Mac: Moxie on 127.0.0.1:8000 ──> Claude API
                                             └─ ~/Moxie/data/moxie.db
```

## Install or update

```bash
./deploy/install.sh
```

Installs the last commit on the current branch into `~/Moxie` and restarts the app. It starts at login and restarts if it crashes. Updating backs up the database first and never replaces it. There are no schema migrations, so a commit that changes a table needs its own plan for the live database.

The live profile is `~/Moxie/data/moxie.db`. The one in the repo (`data/moxie.db`) is only for development. Run a development server on another port:

```bash
uvicorn backend.main:moxie --reload --port 8001
```

## Phone access (once)

1. On the Mac: `brew install --cask tailscale-app`, open Tailscale, approve the system prompts and sign in.
2. On the phone: install Tailscale and sign in with the same account.
3. On the Mac: `tailscale serve --bg 8000`. If it prints a link asking to enable HTTPS, open it and accept.
4. Open the `https://….ts.net` address it prints on the phone.

`tailscale serve status` shows the address again. `tailscale serve --https=443 off` turns phone access off.

The Mac has to be awake.

## Backups

The database is copied to `~/Moxie/backups` every day at 4:00, or when the Mac next wakes. The newest 30 are kept, plus `before-install.db` from the last update. They are on the same disk, so they don't protect against losing the Mac.

To restore one:

```bash
launchctl bootout gui/$UID/com.moxie.server
cp ~/Moxie/backups/2027-01-15.db ~/Moxie/data/moxie.db
launchctl bootstrap gui/$UID ~/Library/LaunchAgents/com.moxie.server.plist
```

## If something is wrong

- **Log:** `~/Moxie/logs/moxie.log`
- **Generating fails:** the Claude sign-in may have lapsed. Run `ant auth login`.
- **Restart:** `launchctl kickstart -k gui/$UID/com.moxie.server`

## Remove

```bash
launchctl bootout gui/$UID/com.moxie.server
launchctl bootout gui/$UID/com.moxie.backup
rm ~/Library/LaunchAgents/com.moxie.{server,backup}.plist
```

This leaves `~/Moxie`, including the database, in place.
