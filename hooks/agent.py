#!/usr/bin/env python3
"""Dashboard agent: tells the dashboard how long this machine has been idle
(keyboard/mouse) and, with --stats, its CPU/RAM/disk/network.

The KVM moves keyboard and mouse with the screens, so the machine with the most
recent input is the one on the screens and the Control Center shows the other one.

- Mac:  runs at login from a LaunchAgent (see mac/install.sh), with --stats.
- PC:   runs at logon from the "Control Center agent" task, idle only (the
        dashboard server, running on the PC, collects the PC's stats itself; it
        can't read idle time because it runs before login, in session 0).

Needs psutil only for --stats. Where to send: see dashboard_client.py.
"""
import ctypes
import os
import platform
import re
import socket
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dashboard_client  # noqa: E402

INTERVAL = 3  # s


def idle_ms():
    """Milliseconds since the last keyboard/mouse input, or None if unknown."""
    if sys.platform == "win32":
        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
        info = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return None
        return (ctypes.windll.kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF
    if sys.platform == "darwin":
        out = subprocess.run(["ioreg", "-c", "IOHIDSystem", "-d", "4"], capture_output=True, text=True).stdout
        m = re.search(r'"HIDIdleTime" = (\d+)', out)
        return int(m.group(1)) // 1_000_000 if m else None
    return None


class Stats:
    def __init__(self):
        import psutil
        self.psutil = psutil
        self.prev_net = None
        psutil.cpu_percent(None)

    def __call__(self):
        ps = self.psutil
        now = time.time()
        vm = ps.virtual_memory()
        net = ps.net_io_counters()
        rx = tx = None
        if self.prev_net:
            pt, pn = self.prev_net
            span = max(0.5, now - pt)
            rx = (net.bytes_recv - pn.bytes_recv) / span
            tx = (net.bytes_sent - pn.bytes_sent) / span
        self.prev_net = (now, net)
        disk = ps.disk_usage("C:\\" if sys.platform == "win32" else "/")
        host = socket.gethostname().split(".")[0]
        if sys.platform == "darwin":
            host = subprocess.run(["scutil", "--get", "ComputerName"], capture_output=True,
                                  text=True).stdout.strip() or host
        return {
            "status": "ok", "host": host, "os": platform.system(),
            "cpu": ps.cpu_percent(None), "ram": vm.percent,
            "ram_used": round(vm.used / 1e9, 1), "ram_total": round(vm.total / 1e9, 1),
            "gpu": None,
            "disks": [{"name": "Disk", "percent": disk.percent, "free_gb": round(disk.free / 1e9)}],
            "rx": rx, "tx": tx, "uptime": int(now - ps.boot_time()),
        }


def main():
    stats = Stats() if "--stats" in sys.argv else None
    once = "--once" in sys.argv
    while True:
        body = {"idle_ms": idle_ms()}
        try:
            if stats:
                body["stats"] = stats()
            dashboard_client.post("/api/agent", body, timeout=3)
            if once:
                print("ok:", {k: v for k, v in body.items() if k != "stats"}, "stats" if stats else "")
        except Exception as e:  # dashboard down or network gone: keep trying
            if once:
                print("error:", e)
                sys.exit(1)
        if once:
            return
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
