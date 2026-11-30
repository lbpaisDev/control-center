# iPad dashboard

Turns an iPad 2 (iOS 9.3.5, Safari 9) into a wall dashboard served by this PC:

- Clock, date, weather (Open-Meteo, location from the iPad, config or IP)
- Spotify now playing + controls (play/pause, skip, seek, volume, shuffle, repeat,
  device switching, playlists). Needs Spotify Premium.
- Google Calendar (secret iCal address)
- Bambu printer status over local MQTT (progress, time left, temps, AMS colours)
- PC stats (CPU, RAM, NVIDIA GPU, disks, network)
- Claude: daily morning brief + which Claude Code conversations need you
- Bottom bar: countdowns, Google Form response counts, page dots, Claude Code status
- Night mode: dim clock (+ running print, Claude status); tap to wake

The page is plain ES5 + prefixed flexbox because iOS 9 Safari has no ES6, `fetch`
or CSS grid. Keep it that way when editing `static/app.js`. Don't use emoji for
icons either: iOS 9 lacks most newer ones; draw them as inline SVG.

## Pages and widgets

The screen is a horizontal slider: swipe left/right (or tap the dots in the
bottom bar). After 2 minutes without a touch it slides back to page 1.

- **Page 1, Overview:** compact version of every widget. Tapping a card opens
  its full page; the Spotify play/skip buttons work right there.
- **Page 2, Home:** clock, weather, agenda (today + tomorrow), next 12 hours
  of weather, big Spotify player
- **Page 3, Workshop:** printer, PC
- **Page 4, Claude:** morning brief + Claude Code conversations (needs you /
  finished, your turn / working)

### Claude page

- **Conversations** come from the Claude Code hooks (`hooks/claude_status.py`,
  see below), listed by the name they have in the Claude app (read from the
  transcript), with the folder underneath. Kept for 8 h in
  `data/claude_sessions.json`, so restarts don't lose them; deleting a
  conversation in the app removes it here too. The bottom-bar chip shows anything waiting on you, plus what
  finished or started in the last 30 min.
- **Morning brief** is written every day at 07:00 by the *iPad morning brief*
  scheduled task in the Claude desktop app (Scheduled in the sidebar). It reads
  Google Calendar, Gmail, Notion and `post_brief.py --context` (Claude sessions,
  printer), then pipes JSON into `hooks/post_brief.py`, which saves it to
  `data/brief.json` via `POST /api/brief` (local only). It runs while the app
  is open; if the app is closed at 07:00 it runs when you next open it.
  Format: see the docstring in `hooks/post_brief.py`.

### Adding a widget

1. **Data (server.py):** write a `fetch_xxx(cfg)` function that returns a dict
   with `"status": "ok"` (or `"not_configured"`, or raise on errors), register
   it in `App.pollers` with a refresh interval, and add `"xxx": snap.get("xxx")`
   to `App.state()`. Settings go in `config.json` under their own key.
2. **Card (static/index.html):** add a `<div class="card grow" id="xxx-card">`
   to a page. For a new page, copy a `<section class="page">` block: it gets a
   dot automatically. Use `.col-half` columns (496 px) for two cards side by
   side, or `.col-left` (400) + `.col-right` (592).
3. **Renderer (static/app.js):** write `function renderXxx(s) { ... setHtml('xxx', html); }`
   and add it to `WIDGETS`. `ring()`, `tile()` and `gauge()` give you the
   progress rings and stat tiles used by the printer and PC cards.
4. **Overview tile (optional):** add a small card to `#page-overview` with
   `data-cmd="page" data-arg="<page id>"` so tapping it opens the full page,
   and a compact renderer (see `renderPrinterMini` / `renderPCMini`). The
   overview grid is 400 + 592 px on top and 290 + 400 + 290 px below; make room
   by narrowing cards or swapping one out.
5. `deploy.ps1`. Static changes reload on the iPad by themselves; server
   changes need the task restart that `deploy.ps1` does.

## Two machines (PC + Mac behind the KVM)

The dashboard runs on the PC and shows the machine that is **not** on the
screens. The KVM moves keyboard and mouse with the displays, so the machine with
the most recent input is the one you're using:

- **PC side:** the *iPad dashboard agent* task (registered by `deploy.ps1`, runs at
  logon) reports the PC's idle time. The server itself can't: it runs before
  login, in session 0.
- **Mac side:** `hooks/agent.py --stats` runs from a LaunchAgent and pushes the
  Mac's idle time and CPU/RAM/disk/network. The Claude Code hooks and the Mac's own
  morning brief post to the PC with the machine id `mac`.

The PC Stats and Claude widgets (and the bottom-bar Claude chip) show the
machine in focus; everything else is shared. The bottom-bar machine chip shows
which one; tap it to show the other for 15 min. If the Mac is off or asleep, the
PC is shown.

Pushes from another machine need the **agent token**, generated on first start in
`data\agent_token.txt` (or set `agent_token` in `config.json`).

**Set up the Mac** (one command in Terminal on the Mac; it asks for the token):

```bash
curl -fsSL http://192.168.1.93:8765/agent/install.sh -o /tmp/dash-install.sh && bash /tmp/dash-install.sh
```

It installs into `~/.ipad-dashboard-agent` (no sudo), writes
`~/.ipad-dashboard-agent.json`, adds the hooks to `~/.claude/settings.json` and
starts the LaunchAgent. Run it again to update; `--uninstall` removes it all.
The Mac's morning brief is a scheduled task in the Mac's Claude app: the prompt is
in `mac/morning-brief-prompt.md`.

**Pages for one machine only:** add `data-machines="mac"` (space-separated ids)
to a `<section class="page">`; it and its dot only appear while that machine is
in focus. Machine labels: `"machines": {"mac": {"label": "Work Mac"}}` in
`config.json`.

## Run (background, from Windows startup)

The server runs as the **iPad dashboard** scheduled task, from a Windows copy in
`%USERPROFILE%\.ipad-dashboard` (the WSL share isn't there before you log in):

| Path | What |
|---|---|
| `app\` | copy of `server.py`, `static\`, `requirements.txt`, replaced by each deploy |
| `config.json` | **your settings: edit this one**, never overwritten |
| `data\` | Spotify login, location, `server.log`, never overwritten |
| `venv\` | Python environment |

Install once, from an **admin** PowerShell. It also adds the firewall rule for
port 8765 on private networks:

```powershell
powershell -ExecutionPolicy Bypass -File \\wsl.localhost\ubuntu\home\lbpais\ipad-dashboard\install-service.ps1
```

The task starts 30 s after boot, before anyone logs in, runs as you without a
stored password (S4U), has no window, retries every minute if it fails, and
never times out.

After changing code in this repo, deploy (copies it over and restarts the task):

```powershell
powershell -ExecutionPolicy Bypass -File \\wsl.localhost\ubuntu\home\lbpais\ipad-dashboard\deploy.ps1
```

After editing `config.json`, restart the task:

```powershell
Stop-ScheduledTask -TaskName 'iPad dashboard'; Start-ScheduledTask -TaskName 'iPad dashboard'
```

Remove: `Unregister-ScheduledTask -TaskName 'iPad dashboard' -Confirm:$false`.

Because it runs without a desktop, the server can't open the Spotify app for
you: start Spotify on the PC yourself (or pick another device on the iPad).

### Run in a console (debugging)

Stop the task first, then `start.ps1` runs the repo's code in a console with the
same `config.json` and `data\`.

## Configure (`%USERPROFILE%\.ipad-dashboard\config.json`)

### Spotify
1. <https://developer.spotify.com/dashboard> → Create app → Web API.
2. Redirect URI: `http://127.0.0.1:8765/spotify/callback` (exactly).
3. Put Client ID and Client secret in `spotify.client_id` / `client_secret`, restart.
4. On the PC open <http://127.0.0.1:8765/spotify/login> and log in once. The
   token is kept in `data/spotify_token.json` and refreshed automatically.

`preferred_device` (default: the PC's hostname) is used when nothing is playing
and you tap play; if Spotify isn't open on the PC, the server starts it.

### Calendar
Google Calendar → Settings → your calendar → Integrate calendar → *Secret address
in iCal format*. Add one entry per calendar under `calendar.sources`.

### Bambu printer
On the printer: Settings → LAN / network: IP address and access code. Serial
number: Bambu Studio → Device, or the printer's settings. Fill `bambu.host`,
`bambu.serial`, `bambu.access_code`. The dashboard only reads status.

### Weather
Set `weather.lat/lon` (and `name`) to pin a place; that always wins. Leave them
`null` to use the iPad's location (allow it when Safari asks), falling back to
an IP-based guess.

### Forms (optional)
Uses the Forms helper Apps Script (`getResponses`). Fill `exec_url`, `token`,
`form_id`; `tally` is the question whose answers are counted (e.g. `Prato`).

### Countdowns / night
`countdowns`: `{label, date: "YYYY-MM-DD", emoji, show_within_days}`.
`night`: `start`, `end` (HH:MM), `wake_seconds`.

## Claude Code status (optional)

Add to `~/.claude/settings.json` (Windows side) so the footer shows when Claude
is working, finished, or waiting for you:

```json
{
  "hooks": {
    "UserPromptSubmit": [{ "hooks": [{ "type": "command", "command": "python \\\\wsl.localhost\\ubuntu\\home\\lbpais\\ipad-dashboard\\hooks\\claude_status.py" }] }],
    "Notification":     [{ "hooks": [{ "type": "command", "command": "python \\\\wsl.localhost\\ubuntu\\home\\lbpais\\ipad-dashboard\\hooks\\claude_status.py" }] }],
    "Stop":             [{ "hooks": [{ "type": "command", "command": "python \\\\wsl.localhost\\ubuntu\\home\\lbpais\\ipad-dashboard\\hooks\\claude_status.py" }] }],
    "SessionEnd":       [{ "hooks": [{ "type": "command", "command": "python \\\\wsl.localhost\\ubuntu\\home\\lbpais\\ipad-dashboard\\hooks\\claude_status.py" }] }]
  }
}
```

The hook never fails a turn: if the dashboard is off it silently does nothing.

## iPad setup

1. Safari → `http://<pc-ip>:8765` → Share → **Add to Home Screen** (runs full screen).
2. Settings → Display & Brightness → Auto-Lock → **Never**.
3. Settings → General → Accessibility → **Guided Access** on; open the dashboard,
   triple-click Home → Start. Locks the iPad to the dashboard.
4. Keep it in landscape. Watch the old battery for swelling; a smart plug that
   cuts charging part of the day helps.

The page reloads itself when files in `static/` change and every 12 hours.

## Security

No login on the LAN: anyone on your Wi-Fi can open the page and control Spotify,
and read what it shows (Claude replies, briefs). Spotify login only works from the
PC itself; the Claude, brief and agent endpoints accept the PC itself or another
machine sending the agent token.
