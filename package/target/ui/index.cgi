#!/usr/bin/env python3
"""Settings window for Docker Apps Shortcuts (opened from the DSM main menu).

GET  index.cgi                 the settings page
GET  index.cgi?action=state    settings, status and detected apps (administrators only)
POST index.cgi?action=save     save settings (JSON body) and refresh
POST index.cgi?action=refresh  refresh now
"""
import json
import os
import re
import subprocess
import sys
import urllib.parse

PKG = "DockerApps"
VAR = f"/var/packages/{PKG}/var"
SETTINGS = os.path.join(VAR, "settings.json")
STATUS = os.path.join(VAR, "status.json")
TRIGGER = os.path.join(VAR, "refresh-now")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, f"/var/packages/{PKG}/target/bin")
from dockerapps import DEFAULTS, clean_web_services, load_settings, settings_rev  # noqa: E402


def reply(body, status="200 OK", ctype="application/json"):
    data = body if isinstance(body, bytes) else (body if isinstance(body, str) else json.dumps(body)).encode()
    sys.stdout.write(f"Status: {status}\r\nContent-Type: {ctype}; charset=utf-8\r\nCache-Control: no-store\r\n\r\n")
    sys.stdout.flush()
    sys.stdout.buffer.write(data)
    sys.exit(0)


def current_user():
    """Ask DSM who is signed in (empty if the session or SynoToken is missing)."""
    env = dict(os.environ)
    token = env.get("HTTP_X_SYNO_TOKEN", "")
    if token:
        env["QUERY_STRING"] = "SynoToken=" + urllib.parse.quote(token)
    try:
        out = subprocess.run(["/usr/syno/synoman/webman/modules/authenticate.cgi"], env=env,
                             capture_output=True, timeout=10).stdout.decode().strip()
    except Exception:
        return ""
    return out.splitlines()[-1].strip() if out else ""


def is_admin(user):
    try:
        with open("/etc/group") as f:
            for line in f:
                parts = line.strip().split(":")
                if parts[0] == "administrators":
                    return user in parts[3].split(",")
    except OSError:
        pass
    return False


def clean(raw):
    s = load_settings()
    if "interval_minutes" in raw:
        s["interval_minutes"] = max(5, min(int(raw["interval_minutes"]), 7 * 24 * 60))
    for k in ("watch_events", "all_users", "download_icons", "probe_unknown_ports", "refresh_menu_cache"):
        if k in raw:
            s[k] = bool(raw[k])
    if "exclude" in raw:
        items = raw["exclude"] if isinstance(raw["exclude"], list) else str(raw["exclude"]).replace("\n", ",").split(",")
        s["exclude"] = sorted({i.strip() for i in items if i.strip()})
    if "hidden" in raw:
        if not isinstance(raw["hidden"], list):
            raise ValueError("The hidden services must be a list.")
        s["hidden"] = sorted({str(k) for k in raw["hidden"] if re.fullmatch(r"\w{1,200}", str(k), re.ASCII)})
    if "web_services" in raw:
        s["web_services"] = clean_web_services(raw["web_services"])
        ids = {"web_" + w["id"] for w in s["web_services"]}  # forget ticks of removed web services
        s["hidden"] = [k for k in s["hidden"] if not re.fullmatch(r"web_[0-9a-f]{12}", k) or k in ids]
    if "icon_url" in raw:
        url = str(raw["icon_url"]).strip() or DEFAULTS["icon_url"]
        if not url.startswith("https://") or "{}" not in url:
            raise ValueError("The icon address must start with https:// and contain {} where the icon name goes.")
        s["icon_url"] = url
    return s


def main():
    q = urllib.parse.parse_qs(os.environ.get("QUERY_STRING", ""))
    action = (q.get("action") or [""])[0]
    if not action:
        with open(os.path.join(HERE, "settings.html"), "rb") as f:
            reply(f.read(), ctype="text/html")

    user = current_user()
    if not user or not is_admin(user):
        reply({"error": "Only administrators can change these settings."}, "403 Forbidden")

    if action == "state":
        try:
            status = json.load(open(STATUS))
        except (OSError, ValueError):
            status = {}
        reply({"settings": load_settings(), "defaults": DEFAULTS, "status": status,
               "docker_access": os.access("/var/run/docker.sock", os.R_OK | os.W_OK), "package_user": PKG})

    if os.environ.get("REQUEST_METHOD") != "POST":
        reply({"error": "Use POST."}, "405 Method Not Allowed")
    raw = sys.stdin.buffer.read(min(int(os.environ.get("CONTENT_LENGTH") or 0), 262144))  # always read the body
    if action == "save":
        try:
            body = json.loads(raw.decode() or "{}")
            if not isinstance(body, dict):
                raise ValueError("Unexpected settings.")
            s = clean(body)
        except (ValueError, TypeError) as e:
            reply({"error": str(e)}, "400 Bad Request")
        tmp = SETTINGS + ".tmp"
        with open(tmp, "w") as f:
            json.dump(s, f, indent=1)
        os.replace(tmp, SETTINGS)
        open(TRIGGER, "w").close()
        reply({"ok": True, "settings": s, "rev": settings_rev()})
    if action == "refresh":
        open(TRIGGER, "w").close()
        reply({"ok": True})
    reply({"error": "Unknown action."}, "400 Bad Request")


main()
