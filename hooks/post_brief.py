#!/usr/bin/env python3
"""Helper for the daily morning-brief scheduled task (one per machine / Claude account).

  python post_brief.py --context   prints what the dashboard knows that the brief
                                   should mention: this machine's Claude Code
                                   conversations (waiting, finished, working) and
                                   the printer's state.
  python post_brief.py < brief.json
                                   saves the brief as this machine's (shown on the
                                   iPad's Claude page when this machine is in
                                   focus). Reads JSON from stdin.

Which dashboard and machine: see dashboard_client.py.

Brief JSON:
  {"date": "YYYY-MM-DD",
   "headline": "one sentence for the day",
   "sections": [{"title": "Calendar", "icon": "calendar|mail|claude|printer|tasks|info",
                 "items": [{"text": "...", "urgent": false}]}]}
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dashboard_client  # noqa: E402


def context():
    state = dashboard_client.get("/api/state")
    me = dashboard_client.config()["machine"]
    now = time.time() * 1000
    sessions = [{
        "conversation": s.get("name"),
        "project": s.get("project"),
        "state": s.get("state"),
        "message": s.get("message"),
        "minutes_ago": round((now - s.get("at", now)) / 60000),
    } for s in state.get("claude") or [] if s.get("machine", me) == me]
    p = state.get("printer") or {}
    printer = {k: p.get(k) for k in ("status", "state", "job", "percent", "remaining_min", "error_code")}
    print(json.dumps({"machine": me, "claude_sessions": sessions, "printer": printer}, indent=2, ensure_ascii=False))


def post():
    body = json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
    print(json.dumps(dashboard_client.post("/api/brief", body, timeout=10)))


if __name__ == "__main__":
    if "--context" in sys.argv[1:]:
        context()
    else:
        post()
