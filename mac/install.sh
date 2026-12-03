#!/bin/bash
# Connects this Mac to the Control Center running on the PC.
#
#   curl -fsSL http://<pc-ip>:8765/agent/install.sh -o /tmp/cc-install.sh && bash /tmp/cc-install.sh
#
# What it does (all inside your user account, no sudo):
#   1. downloads the agent + Claude hook scripts from the dashboard into ~/.control-center-agent
#   2. asks for the agent token (on the PC: %USERPROFILE%\.control-center\data\agent_token.txt)
#      and writes ~/.control-center-agent.json
#   3. makes a small Python venv with psutil (for CPU/RAM/disk stats)
#   4. installs a LaunchAgent that runs the agent at login (idle time + stats every 3 s)
#   5. adds the dashboard hooks to ~/.claude/settings.json (keeps your other settings)
# Run it again to update. Remove: bash ~/.control-center-agent/install.sh --uninstall
set -euo pipefail

DIR="$HOME/.control-center-agent"
CFG="$HOME/.control-center-agent.json"
PLIST="$HOME/Library/LaunchAgents/com.control-center.agent.plist"
LABEL="com.control-center.agent"
URL="${DASHBOARD_URL:-__DASHBOARD_URL__}"
# Match both this name and the old "ipad-dashboard" one when cleaning up hooks.
export HOOK_MARK_RE='(control-center|ipad-dashboard)-agent'

# Older installs were called ipad-dashboard: stop that agent, keep its token.
OLD_LABEL="com.ipad-dashboard.agent"
if [ -f "$HOME/Library/LaunchAgents/$OLD_LABEL.plist" ] || [ -d "$HOME/.ipad-dashboard-agent" ]; then
  launchctl bootout "gui/$(id -u)/$OLD_LABEL" 2>/dev/null || true
  rm -f "$HOME/Library/LaunchAgents/$OLD_LABEL.plist"
  [ -f "$HOME/.ipad-dashboard-agent.json" ] && [ ! -f "$CFG" ] && mv "$HOME/.ipad-dashboard-agent.json" "$CFG"
  rm -rf "$HOME/.ipad-dashboard-agent" "$HOME/.ipad-dashboard-agent.json"
  echo "Removed the old ipad-dashboard agent (token kept)."
fi

if [ "${1:-}" = "--uninstall" ]; then
  launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
  rm -f "$PLIST" "$CFG"
  /usr/bin/python3 - <<'PY'
import json, os, re
p = os.path.expanduser("~/.claude/settings.json")
mark = re.compile(os.environ["HOOK_MARK_RE"])
try:
    s = json.load(open(p))
except Exception:
    raise SystemExit
for ev, groups in list((s.get("hooks") or {}).items()):
    s["hooks"][ev] = [g for g in groups if not mark.search(json.dumps(g))]
    if not s["hooks"][ev]:
        del s["hooks"][ev]
json.dump(s, open(p, "w"), indent=2)
PY
  rm -rf "$DIR"
  echo "Removed the dashboard agent and hooks."
  exit 0
fi

mkdir -p "$DIR"
echo "Downloading from $URL ..."
for f in agent.py dashboard_client.py claude_status.py post_brief.py install.sh morning-brief-prompt.md; do
  curl -fsSL "$URL/agent/$f" -o "$DIR/$f"
done

if [ ! -x "$DIR/venv/bin/python" ]; then
  echo "Creating Python environment ..."
  /usr/bin/python3 -m venv "$DIR/venv"
fi
"$DIR/venv/bin/pip" install -q --disable-pip-version-check psutil
PY="$DIR/venv/bin/python"

# Token: keep a saved one that works, otherwise ask until the dashboard accepts it.
for attempt in 1 2 3 4; do
  if [ -f "$CFG" ] && "$PY" "$DIR/agent.py" --stats --once; then
    break
  fi
  [ "$attempt" = 4 ] && { echo "The dashboard didn't accept the token. Check it and run this again."; exit 1; }
  echo "Agent token (on the PC: %USERPROFILE%\\.control-center\\data\\agent_token.txt):"
  read -r TOKEN
  TOKEN="$(printf '%s' "$TOKEN" | tr -d '[:space:]')"
  [ -n "$TOKEN" ] || continue
  URL="$URL" TOKEN="$TOKEN" /usr/bin/python3 -c 'import json, os; json.dump({"url": os.environ["URL"], "machine": "mac", "token": os.environ["TOKEN"]}, open(os.path.expanduser("~/.control-center-agent.json"), "w"), indent=2)'
  chmod 600 "$CFG"
done
echo "Token accepted."

mkdir -p "$HOME/Library/LaunchAgents"
cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array>
    <string>$PY</string><string>$DIR/agent.py</string><string>--stats</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>30</integer>
  <key>ProcessType</key><string>Background</string>
</dict></plist>
EOF
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
echo "Agent running (LaunchAgent $LABEL)."

HOOK_CMD="$PY $DIR/claude_status.py" /usr/bin/python3 - <<'PY'
import json, os, re
p = os.path.expanduser("~/.claude/settings.json")
mark = re.compile(os.environ["HOOK_MARK_RE"])
os.makedirs(os.path.dirname(p), exist_ok=True)
try:
    s = json.load(open(p))
except FileNotFoundError:
    s = {}
hook = {"type": "command", "command": os.environ["HOOK_CMD"], "timeout": 5}
hooks = s.setdefault("hooks", {})
for ev in ("UserPromptSubmit", "Notification", "Stop", "SessionEnd"):
    groups = [g for g in hooks.get(ev, []) if not mark.search(json.dumps(g))]
    groups.append({"hooks": [hook]})
    hooks[ev] = groups
json.dump(s, open(p, "w"), indent=2)
print("Claude Code hooks added to", p)
PY

echo
echo "Done. Within a few seconds the Control Center shows the Mac whenever the KVM is on the PC."
echo "Morning brief for this Claude account: see $DIR/morning-brief-prompt.md"
