"""Where this machine sends its dashboard data. Shared by the hooks and agent.py.

On the PC that runs the dashboard nothing needs configuring: it posts to
127.0.0.1 as machine "pc". On another machine (the Mac) create
~/.ipad-dashboard-agent.json:

    {"url": "http://192.168.1.93:8765", "machine": "mac", "token": "<agent token>"}

The token is in %USERPROFILE%\\.ipad-dashboard\\data\\agent_token.txt on the PC.
"""
import json
import os
import urllib.request

CONFIG_PATH = os.path.join(os.path.expanduser("~"), ".ipad-dashboard-agent.json")


def config():
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        cfg = {}
    return {
        "url": str(cfg.get("url") or "http://127.0.0.1:8765").rstrip("/"),
        "machine": str(cfg.get("machine") or "pc"),
        "token": str(cfg.get("token") or ""),
    }


def post(path, body, timeout=1):
    """POSTs JSON to the dashboard as this machine; returns the parsed reply."""
    cfg = config()
    body = dict(body, machine=cfg["machine"])
    headers = {"Content-Type": "application/json"}
    if cfg["token"]:
        headers["X-Dashboard-Token"] = cfg["token"]
    req = urllib.request.Request(cfg["url"] + path, data=json.dumps(body).encode("utf-8"), headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8") or "{}")


def get(path, timeout=10):
    with urllib.request.urlopen(config()["url"] + path, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))
