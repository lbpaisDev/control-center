# Control Center

Home control center served by a Windows PC on port 8765 and shown in a browser on the
LAN (here: an iPad 2 on iOS 9.3.5 / Safari 9, so the page must work there). Full docs:
README.md.

## Layout
- `server.py`: Python stdlib HTTP server + pollers (Spotify, weather, calendar, PC stats,
  Bambu printer, Forms, Claude status, morning brief, machines).
- `static/`: the page (`index.html`, `style.css`, `app.js`). Swipeable pages; widgets are
  renderers in `WIDGETS` in `app.js`.
- `hooks/`: Claude Code hooks, the morning-brief helper and the machine agent
  (`agent.py`); `dashboard_client.py` decides where they send (this PC or, from the Mac,
  the PC with the agent token).
- `mac/`: the Mac installer (served at `/agent/install.sh`) and the Mac brief prompt.
- `print/`: the 3D-printable iPad stand (parametric FreeCAD script + STL).

## Rules
- `static/app.js` must stay **ES5** (no let/const, arrows, template strings, fetch,
  classList): iOS 9 Safari. CSS: `-webkit-` prefixed flexbox, no grid, no CSS variables.
  No emoji for icons: inline SVG.
- Never read or print secrets: `config.json`, `data/` (Spotify token, agent token,
  briefs) live in `%USERPROFILE%\.control-center` and are git-ignored. The user edits
  secrets themselves.
- After changing code, deploy: `powershell -ExecutionPolicy Bypass -File deploy.ps1`
  (copies to `%USERPROFILE%\.control-center\app`, restarts the "Control Center" task;
  `-NoRestart` for static-only changes, which the display reloads by itself).
- Verify in the browser at 1024x768 (`http://127.0.0.1:8765`) before saying it works.
- Admin-only steps (`install-service.ps1`, firewall) are run by the user.
- The repo is public on GitHub: no personal data (IPs, names, addresses) in tracked files.
