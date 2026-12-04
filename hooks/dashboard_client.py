"""Where this machine sends its dashboard data. Shared by the hooks and agent.py.

On the PC that runs the dashboard nothing needs configuring: it posts to
127.0.0.1 as machine "pc". From WSL on that PC it posts to the Windows host (the
default gateway) with the agent token from the Windows install, also as "pc".
On another machine (the Mac) create ~/.control-center-agent.json:

    {"url": "http://<pc-ip>:8765", "machine": "mac", "token": "<agent token>"}

The token is in %USERPROFILE%\\.control-center\\data\\agent_token.txt on the PC.
"""
import glob
import json
import os
import socket
import struct
import urllib.request

CONFIG_PATH = os.path.join(os.path.expanduser("~"), ".control-center-agent.json")


def _wsl_defaults():
    """Inside WSL, Windows' 127.0.0.1 isn't reachable: use the Windows host (the
    default gateway) and the agent token of the Windows install. {} elsewhere."""
    if not os.environ.get("WSL_DISTRO_NAME"):
        return {}
    out = {}
    try:
        with open("/proc/net/route") as f:
            for line in f.readlines()[1:]:
                parts = line.split()
                if parts[1] == "00000000":  # default route
                    out["url"] = "http://" + socket.inet_ntoa(struct.pack("<L", int(parts[2], 16))) + ":8765"
                    break
    except (OSError, ValueError, IndexError):
        pass
    for path in glob.glob("/mnt/c/Users/*/.control-center/data/agent_token.txt"):
        try:
            with open(path, encoding="utf-8") as f:
                out["token"] = f.read().strip()
            break
        except OSError:
            pass
    return out


def config():
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        cfg = {}
    wsl = {} if cfg.get("url") else _wsl_defaults()
    return {
        "url": str(cfg.get("url") or wsl.get("url") or "http://127.0.0.1:8765").rstrip("/"),
        "machine": str(cfg.get("machine") or "pc"),
        "token": str(cfg.get("token") or wsl.get("token") or ""),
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
