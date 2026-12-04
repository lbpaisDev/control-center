# Control Center

A home control center that runs on a Windows PC and shows up in any browser on
your network: a spare tablet on the wall, a phone, another screen. It even works
on very old devices: the page is built for an iPad 2 (iOS 9.3.5, Safari 9).

- Clock, date, weather (Open-Meteo; location from the display device, config or IP)
- Spotify now playing + controls (play/pause, skip, seek, volume, shuffle, repeat,
  device switching, playlists). Needs Spotify Premium.
- Google Calendar (secret iCal address)
- Bambu printer status over local MQTT (progress, time left, temps, AMS colours)
- PC stats (CPU, RAM, NVIDIA GPU, disks, network)
- Claude: daily morning brief + which Claude Code conversations need you
- Two machines (PC + Mac): shows both while they're online
- Bottom bar: countdowns, Google Form response counts, page dots, Claude Code status
- Night mode: dim clock (+ running print, Claude status); tap to wake

The page is plain ES5 + prefixed flexbox because iOS 9 Safari has no ES6, `fetch`
or CSS grid. Keep it that way when editing `static/app.js`. Don't use emoji for
icons either: iOS 9 lacks most newer ones; draw them as inline SVG. The layout is
designed for 1024x768 landscape.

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
  `data/claude_sessions.json`, so restarts don't lose them. Closing or leaving a
  conversation (its session ends) keeps it; deleting it in the app removes it
  here too (not for the Mac's or WSL conversations, whose files the server
  can't see; those age out). With several machines each one carries a PC/Mac
  badge. Each machine's brief has a PC / Mac tab in the brief
  card's header (a dot marks urgent items on the other); a long brief scrolls. The bottom-bar chip shows anything
  waiting on you, plus what finished or started in the last 30 min.
- **Morning brief** is written every morning by a scheduled task in the Claude
  desktop app (Scheduled in the sidebar). It reads your calendar, mail, tasks
  and `post_brief.py --context` (Claude sessions, printer), then pipes JSON into
  `hooks/post_brief.py`, which saves it to `data/brief.json` via
  `POST /api/brief` (local only). A ready-made prompt is in
  `mac/morning-brief-prompt.md`. Format: see the docstring in `hooks/post_brief.py`.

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
5. `deploy.ps1`. Static changes reload on the display by themselves; server
   changes need the task restart that `deploy.ps1` does.

## Two machines (PC + Mac)

The server runs on the PC and shows both machines while they're online. Each
side runs a small agent that reports its idle time (the server also works out
which machine is on the screens from it) and, on the Mac, its stats:

- **PC side:** the *Control Center agent* task (registered by `deploy.ps1`, runs at
  logon) reports the PC's idle time. The server itself can't: it runs before
  login, in session 0.
- **Mac side:** `hooks/agent.py --stats` runs from a LaunchAgent and pushes the
  Mac's idle time and CPU/RAM/disk/network. The Claude Code hooks and the Mac's own
  morning brief post to the PC with the machine id `mac`.

The PC Stats and Claude widgets (and the bottom-bar Claude chip) show every
machine that is online at the same time: side-by-side stats, one brief per
machine and conversations tagged with the machine they're on. If the Mac is off
or asleep, only the PC shows, with no labels, as with a single machine.

Pushes from another machine need the **agent token**, generated on first start in
`data\agent_token.txt` (or set `agent_token` in `config.json`).

**Set up the Mac** (one command in Terminal on the Mac; it asks for the token):

```bash
curl -fsSL http://<pc-ip>:8765/agent/install.sh -o /tmp/cc-install.sh && bash /tmp/cc-install.sh
```

It installs into `~/.control-center-agent` (no sudo), writes
`~/.control-center-agent.json`, adds the hooks to `~/.claude/settings.json` and
starts the LaunchAgent. Run it again to update; `--uninstall` removes it all.
The Mac's morning brief is a scheduled task in the Mac's Claude app: the prompt is
in `mac/morning-brief-prompt.md`.

**Pages for one machine only:** add `data-machines="mac"` (space-separated ids)
to a `<section class="page">`; it and its dot only appear while that machine is
online. Machine labels: `"machines": {"mac": {"label": "Work Mac"}}` in
`config.json`.

## Run (background, from Windows startup)

The server runs as the **Control Center** scheduled task, from a Windows copy in
`%USERPROFILE%\.control-center` (a WSL share isn't there before you log in):

| Path | What |
|---|---|
| `app\` | copy of `server.py`, `static\`, `hooks\`, `mac\`, replaced by each deploy |
| `config.json` | **your settings: edit this one**, never overwritten |
| `data\` | Spotify login, location, agent token, `server.log`, never overwritten |
| `venv\` | Python environment |

Install once, from an **admin** PowerShell in the repo folder. It also adds the
firewall rule for port 8765 on private networks (and moves an older
`.ipad-dashboard` install over, if there is one):

```powershell
powershell -ExecutionPolicy Bypass -File .\install-service.ps1
```

The task starts 30 s after boot, before anyone logs in, runs as you without a
stored password (S4U), has no window, retries every minute if it fails, and
never times out.

After changing code in this repo, deploy (copies it over and restarts the task):

```powershell
powershell -ExecutionPolicy Bypass -File .\deploy.ps1
```

After editing `config.json`, restart the task:

```powershell
Stop-ScheduledTask -TaskName 'Control Center'; Start-ScheduledTask -TaskName 'Control Center'
```

Remove: `Unregister-ScheduledTask -TaskName 'Control Center' -Confirm:$false`.

Because it runs without a desktop, the server can't open the Spotify app for
you: start Spotify on the PC yourself (or pick another device on the display).

### Run in a console (debugging)

Stop the task first, then `start.ps1` runs the repo's code in a console with the
same `config.json` and `data\`.

## Configure (`%USERPROFILE%\.control-center\config.json`)

Start from `config.example.json`.

### Spotify
1. <https://developer.spotify.com/dashboard> → Create app → Web API.
2. Redirect URI: `http://127.0.0.1:8765/spotify/callback` (exactly).
3. Put Client ID and Client secret in `spotify.client_id` / `client_secret`, restart.
4. On the PC open <http://127.0.0.1:8765/spotify/login> and log in once. The
   token is kept in `data/spotify_token.json` and refreshed automatically.

`preferred_device` (default: the PC's hostname) is used when nothing is playing
and you tap play; if Spotify isn't open on the PC, the server starts it.
Polling adapts (5 s while playing, 30 s idle, 120 s at night) and a Spotify
rate limit is respected until its Retry-After passes.

### Calendar
Google Calendar → Settings → your calendar → Integrate calendar → *Secret address
in iCal format*. Add one entry per calendar under `calendar.sources`.

### Bambu printer
On the printer: Settings → LAN / network: IP address and access code. Serial
number: Bambu Studio → Device, or the printer's settings. Fill `bambu.host`,
`bambu.serial`, `bambu.access_code`. The dashboard only reads status.

### Weather
Set `weather.lat/lon` (and `name`) to pin a place; that always wins. Leave them
`null` to use the display device's location (allow it when the browser asks),
falling back to an IP-based guess.

### Forms (optional)
Uses a Google Forms helper Apps Script (`getResponses`). Fill `exec_url`, `token`,
`form_id`; `tally` is the question whose answers are counted.

### Countdowns / night
`countdowns`: `{label, date: "YYYY-MM-DD", emoji, show_within_days}`.
`night`: `start`, `end` (HH:MM), `wake_seconds`.

## Claude Code status (optional)

Add to `~/.claude/settings.json` (Windows side) so the footer shows when Claude
is working, finished, or waiting for you. Point it at the copy `deploy.ps1` keeps in
`%USERPROFILE%\.control-center\app\hooks` (not a `\\wsl.localhost\...` checkout: that
only works while WSL is running, and starting it can outlast the hook's timeout):

```json
{
  "hooks": {
    "UserPromptSubmit": [{ "hooks": [{ "type": "command", "command": "python", "args": ["C:\\Users\\you\\.control-center\\app\\hooks\\claude_status.py"], "timeout": 5 }] }],
    "Notification":     [{ "hooks": [{ "type": "command", "command": "python", "args": ["C:\\Users\\you\\.control-center\\app\\hooks\\claude_status.py"], "timeout": 5 }] }],
    "Stop":             [{ "hooks": [{ "type": "command", "command": "python", "args": ["C:\\Users\\you\\.control-center\\app\\hooks\\claude_status.py"], "timeout": 5 }] }],
    "SessionEnd":       [{ "hooks": [{ "type": "command", "command": "python", "args": ["C:\\Users\\you\\.control-center\\app\\hooks\\claude_status.py"], "timeout": 5 }] }]
  }
}
```

**Claude Code in WSL** (e.g. the desktop app's Code tab on a WSL folder) reads
`~/.claude/settings.json` inside WSL instead: add the same block there with
`"command": "python3"` and the WSL path (`/home/you/control-center/hooks/claude_status.py`).
WSL can't reach Windows' 127.0.0.1, so from WSL the hook posts to the Windows host
with the agent token of the Windows install; nothing to configure.

The hook never fails a turn: if the server is off it silently does nothing.

## Display setup

Open `http://<pc-ip>:8765` on the device (the server log prints the address).
For an old iPad as a wall display:

1. Safari → the address → Share → **Add to Home Screen** (runs full screen).
2. Settings → Display & Brightness → Auto-Lock → **Never**.
3. Settings → General → Accessibility → **Guided Access** on; open the dashboard,
   triple-click Home → Start. Locks the iPad to the dashboard.
4. Keep it in landscape. Watch the old battery for swelling; a smart plug that
   cuts charging part of the day helps.

`print/` has a parametric FreeCAD desk stand for an iPad 2 with a cable channel.

The page reloads itself when files in `static/` change and every 12 hours.

## Security

No login on the LAN: anyone on your Wi-Fi can open the page and control Spotify,
and read what it shows (Claude replies, briefs). Spotify login only works from the
PC itself; the Claude, brief and agent endpoints accept the PC itself or another
machine sending the agent token.
