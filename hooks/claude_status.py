#!/usr/bin/env python3
"""Claude Code hook: tells the iPad dashboard what Claude is doing.

Wire it to the UserPromptSubmit, Notification, Stop and SessionEnd hook events.
It reads the hook JSON from stdin, posts a short status to the local dashboard
and always exits 0, so it can never block or fail a Claude Code turn.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

TITLE_RE = re.compile(rb'"type":"(?:custom-title|ai-title)","(?:customTitle|aiTitle)":"((?:[^"\\]|\\.)*)"')


def conversation_title(path):
    """The conversation's name as shown in the Claude app: the last title entry in
    the transcript. Titles are re-written often, so the file's tail is enough."""
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 512 * 1024))
            found = TITLE_RE.findall(f.read())
        return json.loads(b'"' + found[-1] + b'"')[:80] if found else ""
    except Exception:
        return ""


def last_reply(path):
    """Claude's last text reply in the transcript (markdown stripped, max 400 chars)."""
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 1024 * 1024))
            lines = f.read().split(b"\n")
        for raw in reversed(lines):
            if b'"type":"assistant"' not in raw:
                continue
            try:
                content = json.loads(raw.decode("utf-8")).get("message", {}).get("content") or []
            except Exception:
                continue
            texts = [c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text"]
            text = " ".join(t for t in texts if t.strip())
            if text:
                text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)  # links -> their text
                text = re.sub(r"[*`#>|]+", "", text)
                text = re.sub(r"\s+", " ", text).strip()
                return text[:400]
    except Exception:
        pass
    return ""


def main():
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
    except Exception:
        data = {}
    cwd = str(data.get("cwd") or "")
    parts = [p for p in re.split(r"[\\/]", cwd) if p]
    transcript = str(data.get("transcript_path") or "")
    event = data.get("hook_event_name", "")
    body = {
        "reply": last_reply(transcript) if transcript and event in ("Stop", "Notification") else "",
        "event": data.get("hook_event_name", ""),
        "project": parts[-1] if parts else "Claude",
        "title": conversation_title(transcript) if transcript else "",
        "transcript": transcript,
        "session": str(data.get("session_id", ""))[:12],
        "message": str(data.get("message", ""))[:160],
    }
    try:
        import dashboard_client  # where to send it (this PC, or the PC from the Mac)
        dashboard_client.post("/api/claude", body, timeout=1)
    except Exception:
        pass  # dashboard not running or unreachable: ignore


if __name__ == "__main__":
    main()
    sys.exit(0)
