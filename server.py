#!/usr/bin/env python3
"""Control Center server: a home dashboard for any browser, down to iOS 9 Safari.

Runs on the PC, collects data in background threads (Spotify, weather,
calendar, PC stats, Bambu printer, Google Form counts, Claude Code status)
and serves one ES5 page plus a small JSON API the display polls.
"""
import base64
import datetime as dt
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(ROOT, "static")
EXAMPLE_CONFIG_PATH = os.path.join(ROOT, "config.example.json")


def _home_dir():
    """Where config.json and data/ live: --home <dir>, $DASHBOARD_HOME, or next to this file."""
    args = sys.argv[1:]
    if "--home" in args and args.index("--home") + 1 < len(args):
        return os.path.abspath(args[args.index("--home") + 1])
    return os.environ.get("DASHBOARD_HOME") or ROOT


HOME_DIR = _home_dir()
DATA_DIR = os.path.join(HOME_DIR, "data")
CONFIG_PATH = os.path.join(HOME_DIR, "config.json")
USER_AGENT = "control-center/1.0 (personal home dashboard)"

def _setup_logging():
    """Console when there is one, always a small rotating file (pythonw has no console)."""
    from logging.handlers import RotatingFileHandler
    os.makedirs(DATA_DIR, exist_ok=True)
    handlers = [RotatingFileHandler(os.path.join(DATA_DIR, "server.log"),
                                    maxBytes=512 * 1024, backupCount=2, encoding="utf-8")]
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        datefmt="%Y-%m-%d %H:%M:%S")


_setup_logging()
log = logging.getLogger("dashboard")


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def load_config():
    path = CONFIG_PATH
    if not os.path.exists(path):
        log.warning("config.json not found, using config.example.json "
                    "(copy it to config.json and fill it in)")
        path = EXAMPLE_CONFIG_PATH
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def read_json_file(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_json_file(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)


def http_request(method, url, headers=None, body=None, timeout=10, raw=False, resp_headers=None):
    """Small urllib wrapper. Returns (status, parsed JSON | text | bytes | None).
    Pass a dict as resp_headers to receive the response headers."""
    headers = dict(headers or {})
    headers.setdefault("User-Agent", USER_AGENT)
    data = None
    if isinstance(body, (dict, list)):
        data = json.dumps(body).encode("utf-8")
        headers.setdefault("Content-Type", "application/json")
    elif isinstance(body, str):
        data = body.encode("utf-8")
    elif isinstance(body, bytes):
        data = body
    elif method in ("PUT", "POST"):
        data = b""  # Spotify answers 411 without a Content-Length
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status, payload = resp.status, resp.read()
            hdrs = resp.headers
    except urllib.error.HTTPError as e:
        status, payload = e.code, e.read()
        hdrs = e.headers
    if resp_headers is not None and hdrs is not None:
        resp_headers.update({k.lower(): v for k, v in hdrs.items()})
    if raw:
        return status, payload
    if not payload:
        return status, None
    try:
        return status, json.loads(payload.decode("utf-8"))
    except ValueError:
        return status, payload.decode("utf-8", "replace")


def error_text(body):
    if isinstance(body, dict):
        err = body.get("error")
        if isinstance(err, dict):
            return err.get("message") or err.get("reason") or str(err)
        return body.get("error_description") or err or str(body)
    return str(body)[:200] if body else ""


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 80))  # TEST-NET address: picks the LAN route, sends nothing
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def in_service_session():
    """True in Windows session 0, i.e. started as a background task with no desktop."""
    if sys.platform != "win32":
        return False
    import ctypes
    sid = ctypes.c_ulong()
    ok = ctypes.windll.kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(sid))
    return bool(ok) and sid.value == 0


_version_cache = {"at": 0.0, "value": ""}


def static_version():
    """Changes when a file in static/ changes, so the display reloads itself."""
    if time.time() - _version_cache["at"] < 5:
        return _version_cache["value"]
    h = hashlib.md5()
    for name in sorted(os.listdir(STATIC_DIR)):
        try:
            h.update(f"{name}:{os.path.getmtime(os.path.join(STATIC_DIR, name))}".encode())
        except OSError:
            pass
    _version_cache.update(at=time.time(), value=h.hexdigest()[:10])
    return _version_cache["value"]


# --------------------------------------------------------------------------
# Shared state and pollers
# --------------------------------------------------------------------------

class Store:
    def __init__(self):
        self._lock = threading.Lock()
        self._data = {}
        self.last_client = 0.0

    def set(self, key, value):
        with self._lock:
            self._data[key] = value

    def get(self, key):
        with self._lock:
            return self._data.get(key)

    def snapshot(self):
        with self._lock:
            return dict(self._data)

    def touch(self):
        self.last_client = time.time()

    def client_active(self):
        return time.time() - self.last_client < 90


STORE = Store()


class Poller(threading.Thread):
    """Runs fn() every `interval` seconds while a display is polling. `interval` may be a
    function returning the seconds until the next run (for adaptive polling)."""

    def __init__(self, key, fn, interval):
        super().__init__(daemon=True, name=f"poll-{key}")
        self.key, self.fn, self.interval = key, fn, interval
        self._wake = threading.Event()

    def kick(self):
        self._wake.set()

    def run(self):
        first = True
        while True:
            if first or STORE.client_active():
                first = False
                try:
                    STORE.set(self.key, self.fn())
                except Exception as e:  # keep the loop alive whatever happens
                    log.warning("%s: %s", self.key, e)
                    STORE.set(self.key, {"status": "error", "error": str(e)[:300]})
            try:
                wait = self.interval() if callable(self.interval) else self.interval
            except Exception:
                wait = 30
            self._wake.wait(max(1.0, wait))
            self._wake.clear()


# --------------------------------------------------------------------------
# Spotify (Web API, Authorization Code flow)
# --------------------------------------------------------------------------

def pick_image(images, target):
    if not images:
        return None
    best = min(images, key=lambda im: abs((im.get("width") or target) - target))
    return best.get("url")


class RateLimited(RuntimeError):
    pass


class Spotify:
    """Spotify's Web API rate-limits per app over a rolling window. So: poll every
    PLAYING_S while music plays (and right after a track should end), IDLE_S when
    paused or idle, NIGHT_S during night mode; and after a 429 make no request at
    all until its Retry-After has passed (retrying sooner only extends the block)."""
    API = "https://api.spotify.com/v1"
    PLAYING_S, IDLE_S, NIGHT_S = 5, 30, 120
    SCOPES = ("user-read-playback-state user-modify-playback-state "
              "user-read-currently-playing playlist-read-private playlist-read-collaborative")

    def __init__(self, cfg, port):
        self.cfg = cfg
        self.client_id = (cfg.get("client_id") or "").strip()
        self.client_secret = (cfg.get("client_secret") or "").strip()
        # Spotify only accepts http redirects on a loopback IP literal.
        self.redirect_uri = f"http://127.0.0.1:{port}/spotify/callback"
        self.login_page = f"http://127.0.0.1:{port}/spotify/login"
        self.token_path = os.path.join(DATA_DIR, "spotify_token.json")
        self.token = read_json_file(self.token_path)
        self._oauth_state = None
        self._lock = threading.Lock()
        # no requests before this time (after a 429); saved so restarts and deploys respect it
        self.block_path = os.path.join(DATA_DIR, "spotify_block.json")
        self.blocked_until = float((read_json_file(self.block_path, {}) or {}).get("until", 0))
        self.last = None           # last good poll result, kept while rate-limited
        self.is_night = lambda: False

    def next_interval(self):
        """Seconds until the next poll."""
        now = time.time()
        if now < self.blocked_until:
            return self.blocked_until - now + 1
        if self.is_night():
            return self.NIGHT_S
        last = self.last or {}
        if not last.get("is_playing"):
            return self.IDLE_S
        # poll again just after the current track should end, so the next one shows quickly
        left = (last.get("duration_ms", 0) - last.get("progress_ms", 0)) / 1000 - (now - last.get("fetched_at", now))
        return min(self.PLAYING_S, left + 1.5) if left > 0 else self.PLAYING_S

    @property
    def configured(self):
        return bool(self.client_id and self.client_secret)

    @property
    def authorized(self):
        return bool(self.token and self.token.get("refresh_token"))

    # -- auth --------------------------------------------------------------
    def authorize_url(self):
        self._oauth_state = secrets.token_urlsafe(16)
        return "https://accounts.spotify.com/authorize?" + urllib.parse.urlencode({
            "client_id": self.client_id,
            "response_type": "code",
            "redirect_uri": self.redirect_uri,
            "scope": self.SCOPES,
            "state": self._oauth_state,
        })

    def finish_login(self, code, state):
        if not self._oauth_state or state != self._oauth_state:
            raise ValueError("Login state mismatch. Start the login again.")
        self._oauth_state = None
        with self._lock:
            self._token_call({"grant_type": "authorization_code", "code": code,
                              "redirect_uri": self.redirect_uri})

    def _token_call(self, params):
        basic = base64.b64encode(f"{self.client_id}:{self.client_secret}".encode()).decode()
        status, body = http_request(
            "POST", "https://accounts.spotify.com/api/token",
            headers={"Authorization": "Basic " + basic,
                     "Content-Type": "application/x-www-form-urlencoded"},
            body=urllib.parse.urlencode(params))
        if status != 200 or not isinstance(body, dict):
            if (params.get("grant_type") == "refresh_token" and isinstance(body, dict)
                    and body.get("error") == "invalid_grant"):
                self.token = None  # revoked: ask for a new login
                try:
                    os.remove(self.token_path)
                except OSError:
                    pass
            raise RuntimeError(f"Spotify token request failed ({status}): {error_text(body)}")
        token = dict(self.token or {})
        token.update(body)
        token["expires_at"] = time.time() + int(body.get("expires_in", 3600)) - 60
        self.token = token
        write_json_file(self.token_path, token)

    def _access_token(self, force_refresh=False):
        with self._lock:
            if not self.authorized:
                raise RuntimeError("Spotify login needed")
            if force_refresh or time.time() >= self.token.get("expires_at", 0):
                self._token_call({"grant_type": "refresh_token",
                                  "refresh_token": self.token["refresh_token"]})
            return self.token["access_token"]

    def api(self, method, path, body=None, params=None):
        if time.time() < self.blocked_until:
            raise RateLimited(self._blocked_msg())
        url = self.API + path + ("?" + urllib.parse.urlencode(params) if params else "")
        hdrs = {}
        status, data = http_request(method, url, body=body, resp_headers=hdrs,
                                    headers={"Authorization": "Bearer " + self._access_token()})
        if status == 401:
            hdrs = {}
            status, data = http_request(
                method, url, body=body, resp_headers=hdrs,
                headers={"Authorization": "Bearer " + self._access_token(force_refresh=True)})
        if status == 429:
            try:
                retry = int(float(hdrs.get("retry-after", "30")))
            except ValueError:
                retry = 30
            retry = max(5, retry)
            self.blocked_until = time.time() + retry
            try:
                write_json_file(self.block_path, {"until": self.blocked_until})
            except OSError:
                pass
            log.warning("spotify: rate-limited (429), pausing all Spotify requests for %d s", retry)
            raise RateLimited(self._blocked_msg())
        return status, data

    def _blocked_msg(self):
        until = dt.datetime.fromtimestamp(self.blocked_until).strftime("%H:%M")
        return f"Spotify asked the dashboard to slow down. Back at {until}."

    # -- reading -----------------------------------------------------------
    def poll(self):
        if not self.configured:
            return {"status": "not_configured"}
        if not self.authorized:
            return {"status": "login_needed", "login_url": self.login_page}
        try:
            self.last = self._read_player()
        except RateLimited:
            until = int(self.blocked_until * 1000)
            if not self.last:
                return {"status": "rate_limited", "until": until}
            # keep showing the last state (the display moves the progress bar by itself)
            return dict(self.last, paused_until=until)
        return self.last

    def _read_player(self):
        status, d = self.api("GET", "/me/player", params={"additional_types": "episode"})
        if status == 204 or not d:
            return {"status": "idle", "fetched_at": time.time()}
        if status != 200:
            raise RuntimeError(f"Spotify error {status}: {error_text(d)}")
        item = d.get("item") or {}
        if item.get("type") == "episode":
            show = item.get("show") or {}
            images = item.get("images") or show.get("images") or []
            artist, album = show.get("name", ""), ""
        else:
            alb = item.get("album") or {}
            images = alb.get("images") or []
            artist = ", ".join(a.get("name", "") for a in item.get("artists") or [])
            album = alb.get("name", "")
        dev = d.get("device") or {}
        return {
            "status": "ok" if item else "idle",
            "is_playing": bool(d.get("is_playing")),
            "progress_ms": d.get("progress_ms") or 0,
            "duration_ms": item.get("duration_ms") or 0,
            "title": item.get("name", ""),
            "artist": artist,
            "album": album,
            "art": pick_image(images, 300),
            "shuffle": bool(d.get("shuffle_state")),
            "repeat": d.get("repeat_state", "off"),
            "device": {
                "id": dev.get("id"),
                "name": dev.get("name", ""),
                "type": dev.get("type", ""),
                "volume": dev.get("volume_percent"),
            } if dev else None,
            "fetched_at": time.time(),
        }

    def devices(self):
        status, d = self.api("GET", "/me/player/devices")
        if status != 200:
            raise RuntimeError(f"Spotify devices failed ({status}): {error_text(d)}")
        return [{
            "id": x["id"],
            "name": x.get("name", ""),
            "type": x.get("type", ""),
            "active": bool(x.get("is_active")),
            "volume": x.get("volume_percent"),
        } for x in (d or {}).get("devices", []) if x.get("id") and not x.get("is_restricted")]

    def playlists(self):
        status, d = self.api("GET", "/me/playlists", params={"limit": 40})
        if status != 200:
            raise RuntimeError(f"Spotify playlists failed ({status}): {error_text(d)}")
        return [{
            "name": p.get("name", ""),
            "uri": p.get("uri"),
            "image": pick_image(p.get("images") or [], 160),
            "tracks": (p.get("tracks") or {}).get("total"),
        } for p in (d or {}).get("items", []) if p and p.get("uri")]

    # -- control -----------------------------------------------------------
    def _wake_device(self):
        """No active device: pick this PC's Spotify (starting the app if needed)."""
        devices = self.devices()
        # From session 0 Spotify would start on an invisible desktop, so only launch it
        # when the server runs in your own logged-in session.
        if (not devices and self.cfg.get("launch_desktop_app", True) and sys.platform == "win32"
                and not in_service_session()):
            try:
                os.startfile("spotify:")  # noqa: S606 - opens the user's own Spotify app
            except OSError:
                pass
            for _ in range(15):
                time.sleep(1)
                devices = self.devices()
                if devices:
                    break
        if not devices:
            raise RuntimeError("No Spotify device found. Open Spotify on the PC.")
        pref = (self.cfg.get("preferred_device") or socket.gethostname()).lower()
        for dev in devices:
            if pref and pref in dev["name"].lower():
                return dev["id"]
        return devices[0]["id"]

    def command(self, action, arg=None):
        if action == "play":
            body = {"context_uri": arg} if arg else None
            status, d = self.api("PUT", "/me/player/play", body=body)
            if status == 404:
                status, d = self.api("PUT", "/me/player/play", body=body,
                                     params={"device_id": self._wake_device()})
        elif action == "pause":
            status, d = self.api("PUT", "/me/player/pause")
        elif action == "next":
            status, d = self.api("POST", "/me/player/next")
        elif action == "prev":
            status, d = self.api("POST", "/me/player/previous")
        elif action == "volume":
            vol = max(0, min(100, int(arg)))
            status, d = self.api("PUT", "/me/player/volume", params={"volume_percent": vol})
        elif action == "seek":
            status, d = self.api("PUT", "/me/player/seek", params={"position_ms": max(0, int(arg))})
        elif action == "shuffle":
            status, d = self.api("PUT", "/me/player/shuffle",
                                 params={"state": "true" if arg else "false"})
        elif action == "repeat":
            if arg not in ("off", "context", "track"):
                raise ValueError("repeat must be off, context or track")
            status, d = self.api("PUT", "/me/player/repeat", params={"state": arg})
        elif action == "transfer":
            status, d = self.api("PUT", "/me/player", body={"device_ids": [str(arg)], "play": True})
        else:
            raise ValueError(f"Unknown Spotify action: {action}")
        if status >= 300:
            raise RuntimeError(f"Spotify {action} failed ({status}): {error_text(d)}")


class ArtCache:
    """Proxies Spotify cover art so old displays never talk HTTPS to the CDN."""

    def __init__(self, size=60):
        self._items = OrderedDict()
        self._lock = threading.Lock()
        self._size = size

    @staticmethod
    def allowed(url):
        u = urllib.parse.urlsplit(url)
        host = (u.hostname or "").lower()
        return u.scheme == "https" and (host.endswith(".scdn.co") or host.endswith(".spotifycdn.com"))

    def get(self, url):
        with self._lock:
            if url in self._items:
                self._items.move_to_end(url)
                return self._items[url]
        status, body = http_request("GET", url, raw=True, timeout=10)
        if status != 200:
            raise RuntimeError(f"image fetch failed ({status})")
        with self._lock:
            self._items[url] = body
            while len(self._items) > self._size:
                self._items.popitem(last=False)
        return body


# --------------------------------------------------------------------------
# Weather (Open-Meteo, no key) and location
# --------------------------------------------------------------------------

WEATHER_CODES = {
    0: ("Clear", "sun"), 1: ("Mainly clear", "sun"), 2: ("Partly cloudy", "partly"),
    3: ("Overcast", "cloud"), 45: ("Fog", "fog"), 48: ("Rime fog", "fog"),
    51: ("Light drizzle", "drizzle"), 53: ("Drizzle", "drizzle"), 55: ("Heavy drizzle", "drizzle"),
    56: ("Freezing drizzle", "drizzle"), 57: ("Freezing drizzle", "drizzle"),
    61: ("Light rain", "rain"), 63: ("Rain", "rain"), 65: ("Heavy rain", "rain"),
    66: ("Freezing rain", "rain"), 67: ("Freezing rain", "rain"),
    71: ("Light snow", "snow"), 73: ("Snow", "snow"), 75: ("Heavy snow", "snow"),
    77: ("Snow grains", "snow"), 80: ("Showers", "rain"), 81: ("Showers", "rain"),
    82: ("Violent showers", "rain"), 85: ("Snow showers", "snow"), 86: ("Snow showers", "snow"),
    95: ("Thunderstorm", "storm"), 96: ("Thunderstorm, hail", "storm"),
    99: ("Thunderstorm, hail", "storm"),
}


class Location:
    """Where the weather is for: config lat/lon > display geolocation > IP lookup."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.path = os.path.join(DATA_DIR, "location.json")
        self.device_loc = read_json_file(self.path)
        self._ip_loc = None

    def set_from_device(self, lat, lon):
        old = self.device_loc
        moved = not old or abs(old["lat"] - lat) > 0.02 or abs(old["lon"] - lon) > 0.02
        if not moved:
            return False
        name = ""
        try:
            status, d = http_request("GET", "https://nominatim.openstreetmap.org/reverse?" +
                                     urllib.parse.urlencode({"format": "jsonv2", "lat": lat,
                                                             "lon": lon, "zoom": 10}), timeout=8)
            if status == 200 and isinstance(d, dict):
                a = d.get("address") or {}
                name = (a.get("city") or a.get("town") or a.get("village")
                        or a.get("municipality") or a.get("county") or "")
        except Exception as e:
            log.info("reverse geocode failed: %s", e)
        self.device_loc = {"lat": lat, "lon": lon, "name": name, "source": "device",
                           "at": time.time()}
        write_json_file(self.path, self.device_loc)
        return True

    def current(self):
        if self.cfg.get("lat") is not None and self.cfg.get("lon") is not None:
            return {"lat": self.cfg["lat"], "lon": self.cfg["lon"],
                    "name": self.cfg.get("name", ""), "source": "config"}
        if self.device_loc:
            return self.device_loc
        if self._ip_loc is None:
            status, d = http_request("GET", "http://ip-api.com/json/?fields=status,lat,lon,city",
                                     timeout=8)
            if status == 200 and isinstance(d, dict) and d.get("status") == "success":
                self._ip_loc = {"lat": d["lat"], "lon": d["lon"], "name": d.get("city", ""),
                                "source": "ip"}
        return self._ip_loc


def fetch_weather(location):
    loc = location.current()
    if not loc:
        return {"status": "no_location"}
    params = {
        "latitude": loc["lat"], "longitude": loc["lon"], "timezone": "auto", "forecast_days": 5,
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,"
                   "wind_speed_10m,is_day",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,"
                 "precipitation_probability_max,sunrise,sunset",
        "hourly": "temperature_2m,weather_code,precipitation_probability,is_day",
    }
    status, d = http_request("GET", "https://api.open-meteo.com/v1/forecast?" +
                             urllib.parse.urlencode(params), timeout=10)
    if status != 200 or not isinstance(d, dict):
        raise RuntimeError(f"Open-Meteo error {status}: {error_text(d)}")
    cur, daily = d["current"], d["daily"]

    def describe(code):
        return WEATHER_CODES.get(code, ("", "cloud"))

    days = []
    for i, date in enumerate(daily["time"]):
        label, icon = describe(daily["weather_code"][i])
        rain = daily["precipitation_probability_max"][i]
        days.append({"date": date, "label": label, "icon": icon,
                     "max": round(daily["temperature_2m_max"][i]),
                     "min": round(daily["temperature_2m_min"][i]),
                     "rain": rain})
    # next 12 hours, starting with the current hour (times are local, "YYYY-MM-DDTHH:MM")
    hourly, hours = d.get("hourly") or {}, []
    this_hour = str(cur.get("time") or "")[:13]
    for i, ts in enumerate(hourly.get("time") or []):
        if ts[:13] < this_hour or len(hours) >= 12:
            continue
        h_label, h_icon = describe(hourly["weather_code"][i])
        if h_icon == "sun" and not hourly["is_day"][i]:
            h_icon = "moon"
        hours.append({"hour": ts[11:13], "icon": h_icon, "label": h_label,
                      "temp": round(hourly["temperature_2m"][i]),
                      "rain": hourly["precipitation_probability"][i]})
    label, icon = describe(cur["weather_code"])
    if icon == "sun" and not cur.get("is_day"):
        icon = "moon"
    return {
        "hours": hours,
        "status": "ok",
        "place": loc.get("name") or "",
        "source": loc.get("source"),
        "temp": round(cur["temperature_2m"]),
        "feels": round(cur["apparent_temperature"]),
        "humidity": cur.get("relative_humidity_2m"),
        "wind": round(cur.get("wind_speed_10m") or 0),
        "label": label,
        "icon": icon,
        "sunrise": (daily["sunrise"][0] or "")[-5:],
        "sunset": (daily["sunset"][0] or "")[-5:],
        "days": days,
    }


# --------------------------------------------------------------------------
# Calendar (Google Calendar secret iCal address)
# --------------------------------------------------------------------------

def _to_local(value, tz):
    """Returns (aware datetime, is_all_day)."""
    if isinstance(value, dt.datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=tz)
        return value.astimezone(tz), False
    return dt.datetime.combine(value, dt.time.min, tzinfo=tz), True


def fetch_calendar(cfg):
    ccfg = cfg.get("calendar") or {}
    sources = [s for s in ccfg.get("sources", []) if s.get("url")]
    if not sources:
        return {"status": "not_configured"}
    import icalendar
    import recurring_ical_events

    now = dt.datetime.now().astimezone()
    tz = now.tzinfo
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + dt.timedelta(days=int(ccfg.get("days", 7)))
    events, errors = [], []
    for src in sources:
        name = src.get("name", "Calendar")
        try:
            status, body = http_request("GET", src["url"], raw=True, timeout=20)
            if status != 200:
                raise RuntimeError(f"HTTP {status}")
            cal = icalendar.Calendar.from_ical(body)
            for ev in recurring_ical_events.of(cal).between(start, end):
                if str(ev.get("STATUS", "")).upper() == "CANCELLED":
                    continue
                s, all_day = _to_local(ev["DTSTART"].dt, tz)
                if ev.get("DTEND"):
                    e, _ = _to_local(ev["DTEND"].dt, tz)
                elif ev.get("DURATION"):
                    e = s + ev["DURATION"].dt
                else:
                    e = s + (dt.timedelta(days=1) if all_day else dt.timedelta(0))
                if e <= now:
                    continue
                events.append({
                    "title": str(ev.get("SUMMARY", "(no title)")),
                    "location": str(ev.get("LOCATION", ""))[:80],
                    "start": int(s.timestamp() * 1000),
                    "end": int(e.timestamp() * 1000),
                    "all_day": all_day,
                    "cal": name,
                    "color": src.get("color", "#4f8cff"),
                })
        except Exception as e:
            log.warning("calendar %s: %s", name, e)
            errors.append(f"{name}: {e}")
    events.sort(key=lambda x: (x["start"], not x["all_day"]))
    return {"status": "ok", "events": events[:25], "errors": errors}


# --------------------------------------------------------------------------
# PC stats
# --------------------------------------------------------------------------

class PCStats:
    def __init__(self, cfg):
        self.disks = cfg.get("disks") or (["C:\\"] if sys.platform == "win32" else ["/"])
        self._prev_net = None
        self._nvsmi = shutil.which("nvidia-smi")

    def _gpu(self):
        if not self._nvsmi:
            return None
        out = subprocess.run(
            [self._nvsmi, "--query-gpu=name,utilization.gpu,temperature.gpu,memory.used,"
                          "memory.total,power.draw", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        line = (out.stdout or "").strip().splitlines()
        if not line:
            return None
        parts = [p.strip() for p in line[0].split(",")]

        def num(x):
            try:
                return float(x)
            except ValueError:
                return None
        return {"name": parts[0], "util": num(parts[1]), "temp": num(parts[2]),
                "mem_used": num(parts[3]), "mem_total": num(parts[4]),
                "power": num(parts[5]) if len(parts) > 5 else None}

    def __call__(self):
        import psutil
        now = time.time()
        vm = psutil.virtual_memory()
        net = psutil.net_io_counters()
        rx = tx = None
        if self._prev_net:
            pt, pn = self._prev_net
            span = max(0.5, now - pt)
            rx = (net.bytes_recv - pn.bytes_recv) / span
            tx = (net.bytes_sent - pn.bytes_sent) / span
        self._prev_net = (now, net)
        disks = []
        for path in self.disks:
            try:
                du = psutil.disk_usage(path)
                disks.append({"name": path.rstrip("\\/") or path, "percent": du.percent,
                              "free_gb": round(du.free / 1e9)})
            except OSError:
                pass
        try:
            gpu = self._gpu()
        except Exception:
            gpu = None
        return {
            "status": "ok",
            "host": socket.gethostname(),
            "cpu": psutil.cpu_percent(None),
            "ram": vm.percent,
            "ram_used": round(vm.used / 1e9, 1),
            "ram_total": round(vm.total / 1e9, 1),
            "gpu": gpu,
            "disks": disks,
            "rx": rx,
            "tx": tx,
            "uptime": int(now - psutil.boot_time()),
        }


# --------------------------------------------------------------------------
# Bambu printer (local MQTT over TLS, read-only)
# --------------------------------------------------------------------------

class Bambu(threading.Thread):
    def __init__(self, cfg):
        super().__init__(daemon=True, name="bambu")
        self.host = cfg["host"]
        self.serial = cfg["serial"]
        self.code = str(cfg["access_code"])
        self.data = {}
        self.connected = False
        self.error = None
        self.last_msg = 0.0
        self._lock = threading.Lock()
        self._client = None

    def run(self):
        try:
            import paho.mqtt.client as mqtt
        except ImportError:
            self.error = "paho-mqtt is not installed"
            return
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                             client_id=f"control-center-{secrets.token_hex(3)}",
                             protocol=mqtt.MQTTv311)
        client.username_pw_set("bblp", self.code)
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE  # the printer uses a self-signed certificate
        client.tls_set_context(ctx)
        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.on_message = self._on_message
        client.reconnect_delay_set(2, 60)
        self._client = client
        client.connect_async(self.host, 8883, keepalive=60)
        client.loop_start()  # keeps retrying, also the first connection
        while True:
            time.sleep(300)
            if self.connected:
                self._pushall()  # full refresh every 5 min (the printer sends diffs otherwise)

    def _pushall(self):
        self._client.publish(f"device/{self.serial}/request", json.dumps(
            {"pushing": {"sequence_id": "0", "command": "pushall", "version": 1, "push_target": 1}}))

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        if reason_code.is_failure:
            self.error = f"Printer refused the connection ({reason_code}). Check the access code."
            return
        self.connected = True
        self.error = None
        client.subscribe(f"device/{self.serial}/report")
        self._pushall()

    def _on_disconnect(self, client, userdata, flags, reason_code, properties=None):
        self.connected = False
        self.error = f"Disconnected ({reason_code})"

    def _on_message(self, client, userdata, msg):
        try:
            payload = json.loads(msg.payload.decode("utf-8", "replace"))
        except ValueError:
            return
        p = payload.get("print")
        if isinstance(p, dict):
            with self._lock:
                self.data.update(p)
                self.last_msg = time.time()

    def snapshot(self):
        with self._lock:
            p = dict(self.data)
        if not p:
            return {"status": "connecting", "error": self.error}

        def num(v):
            try:
                return round(float(v))
            except (TypeError, ValueError):
                return None

        nozzle, nozzle_t = num(p.get("nozzle_temper")), num(p.get("nozzle_target_temper"))
        if nozzle is None:  # newer firmware packs (target << 16 | current) here
            try:
                packed = int(p["device"]["extruder"]["info"][0]["temp"])
                nozzle, nozzle_t = packed & 0xFFFF, packed >> 16
            except (KeyError, IndexError, TypeError, ValueError):
                pass
        ams_info = p.get("ams") or {}
        tray_now = str(ams_info.get("tray_now", ""))
        trays = []
        try:
            for unit in ams_info.get("ams") or []:
                for tray in unit.get("tray") or []:
                    idx = int(unit.get("id", 0)) * 4 + int(tray.get("id", 0))
                    color = tray.get("tray_color") or ""
                    trays.append({
                        "color": "#" + color[:6] if len(color) >= 6 else None,
                        "type": tray.get("tray_type") or "",
                        "remain": tray.get("remain"),
                        "active": str(idx) == tray_now,
                    })
        except (TypeError, ValueError):
            pass
        return {
            "status": "ok" if self.connected else "offline",
            "error": self.error,
            "state": p.get("gcode_state") or "IDLE",
            "percent": num(p.get("mc_percent")) or 0,
            "remaining_min": num(p.get("mc_remaining_time")) or 0,
            "layer": p.get("layer_num"),
            "total_layers": p.get("total_layer_num"),
            "job": p.get("subtask_name") or "",
            "nozzle": nozzle,
            "nozzle_target": nozzle_t,
            "bed": num(p.get("bed_temper")),
            "bed_target": num(p.get("bed_target_temper")),
            "chamber": num(p.get("chamber_temper")),
            "error_code": p.get("print_error") or 0,
            "ams": trays,
            "updated": int(self.last_msg * 1000),
        }


# --------------------------------------------------------------------------
# Google Form response counts (via the user's Forms helper Apps Script)
# --------------------------------------------------------------------------

def fetch_forms(cfg):
    items = [f for f in cfg.get("forms") or []
             if f.get("exec_url") and f.get("token") and f.get("form_id")]
    if not items:
        return {"status": "not_configured"}
    out = []
    for f in items:
        label = f.get("label") or "Form"
        try:
            status, d = http_request("POST", f["exec_url"], timeout=25, body={
                "token": f["token"], "action": "getResponses", "formId": f["form_id"]})
            if status != 200 or not isinstance(d, dict) or not d.get("ok"):
                raise RuntimeError(error_text(d) or f"HTTP {status}")
            res = d.get("result") or {}
            tally = {}
            question = f.get("tally")
            if question:
                for r in res.get("responses") or []:
                    value = (r.get("answers") or {}).get(question)
                    if value:
                        tally[str(value)] = tally.get(str(value), 0) + 1
            out.append({"label": label, "count": res.get("count", 0), "tally": tally})
        except Exception as e:
            out.append({"label": label, "error": str(e)[:120]})
    return {"status": "ok", "items": out}


# --------------------------------------------------------------------------
# Claude Code status (fed by hooks/claude_status.py)
# --------------------------------------------------------------------------

class ClaudeStatus:
    STATES = {"UserPromptSubmit": "working", "PreToolUse": "working", "PostToolUse": "working",
              "Notification": "waiting", "Stop": "done"}

    def __init__(self):
        self._lock = threading.Lock()
        self.path = os.path.join(DATA_DIR, "claude_sessions.json")
        self._sessions = read_json_file(self.path, {}) or {}  # survives server restarts

    def _save(self):
        try:
            write_json_file(self.path, self._sessions)
        except OSError as e:
            log.warning("could not save Claude sessions: %s", e)

    def update(self, body, machine):
        event = str(body.get("event", ""))
        project = str(body.get("project") or "Claude")[:60]
        key = machine + ":" + str(body.get("session") or project)[:40]
        with self._lock:
            if event == "SessionEnd":
                # The Claude app ends a session's process when you leave or close it, but
                # the conversation stays in its list: keep it (it was mid-turn: now done).
                # It goes when its transcript is deleted (this PC) or after 8 h.
                old = self._sessions.get(key)
                if old and old.get("state") == "working":
                    old["state"] = "done"
                    old["at"] = int(time.time() * 1000)
                    self._save()
                return
            state = self.STATES.get(event)
            if state:
                old = self._sessions.get(key, {})
                transcript = str(body.get("transcript") or "")
                self._sessions[key] = {"machine": machine, "project": project, "state": state,
                                       "title": str(body.get("title") or old.get("title") or "")[:80],
                                       "transcript": transcript if transcript.endswith(".jsonl") else "",
                                       "message": str(body.get("message") or "")[:160],
                                       # Claude's last reply; cleared while it works on the next one
                                       "reply": "" if state == "working" else str(body.get("reply") or old.get("reply") or "")[:400],
                                       "at": int(time.time() * 1000)}
                self._save()

    def snapshot(self, local_machine):
        """Conversations seen in the last 8 h. For this PC's conversations the transcript
        must still exist (deleting one in the Claude app removes it here too); other
        machines' paths, and WSL paths (/home/...), can't be checked from here.
        Paths stay server-side."""
        now = time.time() * 1000
        with self._lock:
            changed = False
            for key in list(self._sessions):
                s = self._sessions[key]
                s.setdefault("machine", local_machine)  # entries saved before machines existed
                t = s.get("transcript") or ""
                native = bool(os.path.splitdrive(t)[0]) if os.name == "nt" else t.startswith("/")
                gone = s["machine"] == local_machine and native and not os.path.exists(t)
                if now - s["at"] > 8 * 3600e3 or gone:
                    del self._sessions[key]
                    changed = True
            if changed:
                self._save()
            out = [{"machine": s["machine"], "name": s.get("title") or s["project"], "project": s["project"],
                    "state": s["state"], "message": s["message"], "reply": s.get("reply", ""), "at": s["at"]}
                   for s in self._sessions.values()]
            return sorted(out, key=lambda s: -s["at"])


# --------------------------------------------------------------------------
# Morning brief (written by the daily scheduled Claude task via hooks/post_brief.py)
# --------------------------------------------------------------------------

class Brief:
    ICONS = ("calendar", "mail", "claude", "printer", "tasks", "info")

    def __init__(self, local_machine):
        self.local = local_machine
        self.data = {}  # machine id -> brief
        for name in os.listdir(DATA_DIR) if os.path.isdir(DATA_DIR) else []:
            m = re.match(r"^brief(?:-([a-z0-9-]+))?\.json$", name)
            if m:
                self.data[m.group(1) or local_machine] = read_json_file(os.path.join(DATA_DIR, name))

    def _path(self, machine):
        return os.path.join(DATA_DIR, "brief.json" if machine == self.local else f"brief-{machine}.json")

    @staticmethod
    def _clean(body):
        """Keeps only the expected fields, with length limits."""
        if not isinstance(body, dict):
            raise ValueError("brief must be a JSON object")
        sections = []
        for sec in (body.get("sections") or [])[:8]:
            if not isinstance(sec, dict):
                continue
            items = []
            for it in (sec.get("items") or [])[:10]:
                if isinstance(it, str):
                    it = {"text": it}
                if isinstance(it, dict) and str(it.get("text", "")).strip():
                    items.append({"text": str(it["text"])[:220], "urgent": bool(it.get("urgent"))})
            icon = str(sec.get("icon") or "info")
            sections.append({"title": str(sec.get("title") or "")[:40],
                             "icon": icon if icon in Brief.ICONS else "info",
                             "items": items})
        return {
            "date": str(body.get("date") or dt.date.today().isoformat())[:10],
            "headline": str(body.get("headline") or "")[:240],
            "sections": sections,
            "generated_at": int(time.time() * 1000),
        }

    def save(self, body, machine):
        brief = self._clean(body)
        write_json_file(self._path(machine), brief)
        self.data[machine] = brief
        return brief


# --------------------------------------------------------------------------
# Machines: this PC plus others (the Mac) that push their data with hooks/agent.py.
# The page shows every machine that is online. Idle times also tell which one is
# on the screens (the KVM moves keyboard and mouse with them): the most recently used.
# --------------------------------------------------------------------------

MACHINE_ID = re.compile(r"^[a-z0-9-]{1,20}$")


class Machines:
    OFFLINE_AFTER = 30  # s without an agent report

    def __init__(self, cfg):
        self.local = str(cfg.get("machine_id") or "pc")
        self.labels = {self.local: "PC"}
        for mid, m in (cfg.get("machines") or {}).items():
            if MACHINE_ID.match(mid):
                self.labels[mid] = str((m or {}).get("label") or mid.title())[:24]
        self._lock = threading.Lock()
        self._agents = {}  # id -> {"idle_ms", "stats", "at"}

    def report(self, mid, body):
        idle = body.get("idle_ms")
        stats = body.get("stats")
        with self._lock:
            old = self._agents.get(mid, {})
            if not old or time.time() - old["at"] > self.OFFLINE_AFTER:
                log.info("machine %s is online (idle %s ms)", mid, idle)
            self._agents[mid] = {
                "idle_ms": int(idle) if isinstance(idle, (int, float)) and idle >= 0 else None,
                "stats": stats if isinstance(stats, dict) else old.get("stats"),
                "at": time.time(),
            }

    def snapshot(self, local_stats, briefs):
        now = time.time()
        with self._lock:
            agents = dict(self._agents)
        out = {}
        for mid in list(self.labels) + [m for m in agents if m not in self.labels]:
            a = agents.get(mid)
            fresh = bool(a) and now - a["at"] < self.OFFLINE_AFTER
            idle = a["idle_ms"] + int((now - a["at"]) * 1000) if fresh and a["idle_ms"] is not None else None
            stats = local_stats if mid == self.local else (a or {}).get("stats") if fresh else None
            out[mid] = {"label": self.labels.get(mid, mid.title()), "online": mid == self.local or fresh,
                        "idle_ms": idle, "pc": stats, "brief": briefs.get(mid)}
        online = [m for m in out if out[m]["online"]]
        known = [m for m in online if out[m]["idle_ms"] is not None]
        active = min(known, key=lambda m: out[m]["idle_ms"]) if len(known) == len(online) and known else None
        for m in out:
            out[m]["active"] = m == active
        # show a machine that isn't on the screens; with one machine (or no idea), show this PC
        others = [m for m in online if m != active]
        focus = others[0] if active and others else self.local
        return out, focus


# --------------------------------------------------------------------------
# App + HTTP
# --------------------------------------------------------------------------

class App:
    def __init__(self, cfg):
        self.cfg = cfg
        self.port = int(cfg.get("port", 8765))
        self.spotify = Spotify(cfg.get("spotify") or {}, self.port)
        self.spotify.is_night = self.is_night
        self.art = ArtCache()
        self.location = Location(cfg.get("weather") or {})
        self.machines = Machines(cfg)
        self.claude = ClaudeStatus()
        self.brief = Brief(self.machines.local)
        self.agent_token = self._agent_token(cfg)
        b = cfg.get("bambu") or {}
        self.bambu = Bambu(b) if all(b.get(k) for k in ("host", "serial", "access_code")) else None
        self.pollers = {
            "spotify": Poller("spotify", self.spotify.poll, self.spotify.next_interval),
            "weather": Poller("weather", lambda: fetch_weather(self.location), 900),
            "calendar": Poller("calendar", lambda: fetch_calendar(cfg), 600),
            "pc": Poller("pc", PCStats(cfg.get("pc") or {}), 3),
            "forms": Poller("forms", lambda: fetch_forms(cfg), 600),
        }

    def start(self):
        for p in self.pollers.values():
            p.start()
        if self.bambu:
            self.bambu.start()

    def is_night(self):
        """Inside the configured night window (the display shows only a dim clock)."""
        n = self.cfg.get("night") or {}
        try:
            s = [int(x) for x in n["start"].split(":")]
            e = [int(x) for x in n["end"].split(":")]
        except (KeyError, ValueError, AttributeError):
            return False
        now = dt.datetime.now()
        m, s, e = now.hour * 60 + now.minute, s[0] * 60 + s[1], e[0] * 60 + e[1]
        return (s <= m < e) if s < e else (m >= s or m < e)

    @staticmethod
    def _agent_token(cfg):
        """Shared secret other machines send in X-Dashboard-Token. From config, else
        generated once into data/agent_token.txt (copy it to the Mac's agent config)."""
        if cfg.get("agent_token"):
            return str(cfg["agent_token"])
        path = os.path.join(DATA_DIR, "agent_token.txt")
        try:
            with open(path, encoding="utf-8") as f:
                token = f.read().strip()
            if token:
                return token
        except OSError:
            pass
        token = secrets.token_hex(16)  # lower-case hex: easy to read and type on the Mac
        with open(path, "w", encoding="utf-8") as f:
            f.write(token + "\n")
        return token

    @staticmethod
    def _with_age(sp):
        if sp and sp.get("fetched_at"):
            sp = dict(sp)
            sp["age_ms"] = int((time.time() - sp.pop("fetched_at")) * 1000)
        return sp

    def state(self):
        snap = STORE.snapshot()
        machines, focus = self.machines.snapshot(snap.get("pc"), self.brief.data)
        return {
            "machines": machines,
            "focus": focus,
            "version": static_version(),
            "server_time": int(time.time() * 1000),
            "spotify": self._with_age(snap.get("spotify")),
            "weather": snap.get("weather"),
            "calendar": snap.get("calendar"),
            "printer": self.bambu.snapshot() if self.bambu else {"status": "not_configured"},
            "forms": snap.get("forms"),
            "claude": self.claude.snapshot(self.machines.local),
            "config": {
                "night": self.cfg.get("night"),
                "countdowns": self.cfg.get("countdowns") or [],
            },
        }

    def spotify_command(self, action, arg):
        self.spotify.command(action, arg)
        time.sleep(0.4)  # Spotify needs a moment before the new state shows up
        try:
            STORE.set("spotify", self.spotify.poll())
        except Exception as e:
            log.warning("spotify refresh after %s: %s", action, e)
        return self._with_age(STORE.get("spotify"))


APP = None

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8", ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8", ".png": "image/png", ".svg": "image/svg+xml",
    ".ico": "image/x-icon", ".json": "application/json",
}

PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>Dashboard</title>
<style>body{{font-family:sans-serif;background:#111;color:#eee;padding:40px}}</style>
</head><body><h2>{title}</h2><p>{text}</p></body></html>"""


class Handler(BaseHTTPRequestHandler):
    server_version = "control-center"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass  # displays poll every 2 s; keep the console readable

    def _send(self, status, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _page(self, status, title, text):
        import html
        self._send(status, PAGE.format(title=html.escape(title), text=html.escape(text)),
                   "text/html; charset=utf-8")

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 256 * 1024:
            raise ValueError("body too large")
        raw = self.rfile.read(n) if n else b""
        return json.loads(raw.decode("utf-8")) if raw else {}

    def _is_local(self):
        return self.client_address[0] in ("127.0.0.1", "::1")

    def _machine(self, body):
        """Which machine a push comes from, or None if it isn't allowed. This PC needs
        no token from 127.0.0.1; anything else (the Mac, WSL on this PC) must send
        the agent token."""
        mid = str(body.get("machine") or APP.machines.local)
        if not MACHINE_ID.match(mid):
            return None
        if self._is_local() and mid == APP.machines.local:
            return mid
        token = (self.headers.get("X-Dashboard-Token") or "").strip()
        if token and hmac.compare_digest(token.encode(), APP.agent_token.encode()):
            return mid
        return None

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        path, query = url.path, urllib.parse.parse_qs(url.query)
        try:
            if path == "/api/state":
                STORE.touch()
                return self._send(200, APP.state())
            if path == "/api/spotify/devices":
                return self._send(200, {"devices": APP.spotify.devices()})
            if path == "/api/spotify/playlists":
                return self._send(200, {"playlists": APP.spotify.playlists()})
            if path == "/api/art":
                src = (query.get("u") or [""])[0]
                if not ArtCache.allowed(src):
                    return self._send(400, {"error": "image host not allowed"})
                return self._send(200, APP.art.get(src), "image/jpeg",
                                  {"Cache-Control": "max-age=86400"})
            if path == "/spotify/login":
                if not self._is_local():
                    return self._page(403, "Open this on the PC",
                                      f"Open {APP.spotify.login_page} in a browser on the PC.")
                if not APP.spotify.configured:
                    return self._page(400, "Spotify not configured",
                                      "Add client_id and client_secret to config.json "
                                      "and restart the server.")
                return self._send(302, b"", extra={"Location": APP.spotify.authorize_url()})
            if path == "/spotify/callback":
                if "error" in query:
                    return self._page(400, "Spotify login cancelled", query["error"][0])
                APP.spotify.finish_login((query.get("code") or [""])[0],
                                         (query.get("state") or [""])[0])
                APP.pollers["spotify"].kick()
                return self._page(200, "Spotify connected",
                                  "You can close this tab. The Control Center will update in a few seconds.")
            if path.startswith("/agent/"):
                return self._agent_file(path[len("/agent/"):])
            return self._static(path)
        except Exception as e:
            log.warning("GET %s: %s", path, e)
            return self._send(500, {"error": str(e)[:300]})

    def do_POST(self):
        path = urllib.parse.urlsplit(self.path).path
        try:
            body = self._body()
            if path == "/api/spotify/cmd":
                sp = APP.spotify_command(str(body.get("action")), body.get("arg"))
                return self._send(200, {"ok": True, "spotify": sp})
            if path == "/api/location":
                lat, lon = float(body["lat"]), float(body["lon"])
                if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                    raise ValueError("bad coordinates")
                if APP.location.set_from_device(lat, lon):
                    APP.pollers["weather"].kick()
                return self._send(200, {"ok": True})
            if path in ("/api/claude", "/api/brief", "/api/agent"):
                machine = self._machine(body)
                if not machine:
                    sent = self.headers.get("X-Dashboard-Token") or ""
                    log.warning("rejected %s from %s (machine %r): missing or wrong agent token "
                                "(got %d chars, expected %d)", path, self.client_address[0],
                                body.get("machine"), len(sent), len(APP.agent_token))
                    return self._send(403, {"error": "not allowed: local only, or a valid agent token"})
                if path == "/api/claude":
                    APP.claude.update(body, machine)
                    return self._send(200, {"ok": True})
                if path == "/api/agent":
                    APP.machines.report(machine, body)
                    return self._send(200, {"ok": True})
                saved = APP.brief.save(body, machine)
                log.info("morning brief saved for %s on %s (%d sections)", saved["date"], machine,
                         len(saved["sections"]))
                return self._send(200, {"ok": True, "sections": len(saved["sections"])})
            return self._send(404, {"error": "not found"})
        except Exception as e:
            log.warning("POST %s: %s", path, e)
            return self._send(400, {"error": str(e)[:300]})

    # Files the Mac installer downloads (no secrets in them; the token is typed on the Mac).
    AGENT_FILES = {"install.sh": "mac", "morning-brief-prompt.md": "mac", "agent.py": "hooks",
                   "dashboard_client.py": "hooks", "claude_status.py": "hooks", "post_brief.py": "hooks"}

    def _agent_file(self, name):
        folder = self.AGENT_FILES.get(name)
        if not folder:
            return self._send(404, {"error": "not found"})
        with open(os.path.join(ROOT, folder, name), "rb") as f:
            data = f.read()
        if name == "install.sh":
            host = self.headers.get("Host") or f"{lan_ip()}:{APP.port}"
            data = data.replace(b"__DASHBOARD_URL__", ("http://" + host).encode())
        return self._send(200, data, "text/plain; charset=utf-8")

    def _static(self, path):
        rel = "index.html" if path in ("", "/") else path.lstrip("/")
        full = os.path.normpath(os.path.join(STATIC_DIR, rel))
        if not full.startswith(os.path.normpath(STATIC_DIR) + os.sep) or not os.path.isfile(full):
            return self._send(404, {"error": "not found"})
        with open(full, "rb") as f:
            data = f.read()
        ext = os.path.splitext(full)[1].lower()
        return self._send(200, data, CONTENT_TYPES.get(ext, "application/octet-stream"))


def main():
    global APP
    cfg = load_config()
    APP = App(cfg)
    APP.start()
    server = ThreadingHTTPServer(("0.0.0.0", APP.port), Handler)
    server.daemon_threads = True
    log.info("Dashboard running (config: %s).", CONFIG_PATH if os.path.exists(CONFIG_PATH)
             else EXAMPLE_CONFIG_PATH)
    log.info("  LAN:           http://%s:%d", lan_ip(), APP.port)
    log.info("  This PC:       http://127.0.0.1:%d", APP.port)
    if APP.spotify.configured and not APP.spotify.authorized:
        log.info("  Spotify login: %s (open on this PC)", APP.spotify.login_page)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
