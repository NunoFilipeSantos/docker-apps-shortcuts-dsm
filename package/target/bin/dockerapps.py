#!/usr/bin/env python3
"""Docker Apps Shortcuts for Synology DSM.

Keeps a DSM main-menu shortcut for every web app running in Container Manager,
and for any other web address added in the settings window.
Runs as the package's own unprivileged user. Uses only the Python standard
library and the ImageMagick `convert` that ships with DSM.

    dockerapps.py daemon    run the refresh loop (started by start-stop-status)
    dockerapps.py once      refresh once and exit
"""
import hashlib
import http.client
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request

PKG = os.environ.get("SYNOPKG_PKGNAME", "DockerApps")
TARGET = os.environ.get("SYNOPKG_PKGDEST", f"/var/packages/{PKG}/target")
VAR = os.environ.get("SYNOPKG_PKGVAR", f"/var/packages/{PKG}/var")
UI = os.path.join(TARGET, "ui")
SETTINGS = os.path.join(VAR, "settings.json")
STATUS = os.path.join(VAR, "status.json")
TRIGGER = os.path.join(VAR, "refresh-now")
LOG = os.path.join(VAR, "dockerapps.log")
DOCKER_SOCK = "/var/run/docker.sock"
PREFIX = "SYNO.SDS.DockerShortcuts."
SETTINGS_APP = "SYNO.SDS.DockerApps.Settings"
SETTINGS_WINDOW = "SYNO.SDS.DockerApps.MainWindow"
SIZES = (16, 24, 32, 48, 64, 72, 128, 256)

DEFAULTS = {
    "interval_minutes": 60,          # full refresh every N minutes
    "watch_events": True,            # also refresh right after a container starts or stops
    "exclude": ["watchtower", "gluetun"],  # container names (or image names) to never show
    "hidden": [],                    # keys of services unticked in the settings window
    "web_services": [],              # other web addresses: [{"id", "title", "url", "icon"}]
    "all_users": False,              # False: shortcuts only for administrators
    "download_icons": True,          # fetch icons from icon_url; False: plain coloured tiles
    "icon_url": "https://cdn.jsdelivr.net/gh/homarr-labs/dashboard-icons/png/{}.png",
    "probe_unknown_ports": True,     # for unknown images, use the first published port that answers HTTP
    "refresh_menu_cache": True,      # make DSM rebuild its cached main menu after a change
}

# Well-known images: keyword -> (port inside the container, path, title, icon slug).
# Anything else is found from its published ports, or from dsm.shortcut.* labels.
KNOWN = {
    "radarr": (7878, "/", "Radarr", "radarr"), "sonarr": (8989, "/", "Sonarr", "sonarr"),
    "prowlarr": (9696, "/", "Prowlarr", "prowlarr"), "bazarr": (6767, "/", "Bazarr", "bazarr"),
    "whisparr": (6969, "/", "Whisparr", "whisparr"), "lidarr": (8686, "/", "Lidarr", "lidarr"),
    "readarr": (8787, "/", "Readarr", "readarr"), "jackett": (9117, "/", "Jackett", "jackett"),
    "transmission": (9091, "/transmission/web/", "Transmission", "transmission"),
    "qbittorrent": (8080, "/", "qBittorrent", "qbittorrent"), "sabnzbd": (8080, "/", "SABnzbd", "sabnzbd"),
    "nzbget": (6789, "/", "NZBGet", "nzbget"), "dispatcharr": (9191, "/", "Dispatcharr", "dispatcharr"),
    "plex": (32400, "/web/", "Plex", "plex"), "jellyfin": (8096, "/", "Jellyfin", "jellyfin"),
    "emby": (8096, "/", "Emby", "emby"), "overseerr": (5055, "/", "Overseerr", "overseerr"),
    "jellyseerr": (5055, "/", "Jellyseerr", "jellyseerr"), "tautulli": (8181, "/", "Tautulli", "tautulli"),
    "portainer": (9000, "/", "Portainer", "portainer"), "homeassistant": (8123, "/", "Home Assistant", "home-assistant"),
    "home-assistant": (8123, "/", "Home Assistant", "home-assistant"), "nextcloud": (80, "/", "Nextcloud", "nextcloud"),
    "vaultwarden": (80, "/", "Vaultwarden", "vaultwarden"), "uptime-kuma": (3001, "/", "Uptime Kuma", "uptime-kuma"),
    "pihole": (80, "/admin/", "Pi-hole", "pi-hole"), "adguardhome": (3000, "/", "AdGuard Home", "adguard-home"),
    "grafana": (3000, "/", "Grafana", "grafana"), "immich": (2283, "/", "Immich", "immich"),
    "paperless": (8000, "/", "Paperless-ngx", "paperless-ngx"), "kiwix": (8080, "/", "Kiwix", "kiwix"),
}


def log(*a):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + " ".join(str(x) for x in a)
    print(line, flush=True)
    try:
        if os.path.exists(LOG) and os.path.getsize(LOG) > 512 * 1024:
            os.replace(LOG, LOG + ".1")
        with open(LOG, "a") as f:
            f.write(line + "\n")
    except OSError:
        pass


def load_settings():
    s = dict(DEFAULTS)
    try:
        with open(SETTINGS) as f:
            s.update({k: v for k, v in json.load(f).items() if k in DEFAULTS})
    except (OSError, ValueError):
        pass
    s["interval_minutes"] = max(5, min(int(s["interval_minutes"]), 7 * 24 * 60))
    return s


def settings_rev():
    """Changes with every save, so the settings window can tell which settings a check used."""
    try:
        return str(os.stat(SETTINGS).st_mtime_ns)
    except OSError:
        return ""


def clean_web_services(items):
    """Validate the web services from the settings window. Raises ValueError with a readable message."""
    if not isinstance(items, list) or len(items) > 100:
        raise ValueError("Web services must be a list of at most 100 entries.")
    out, seen = [], set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("Each web service needs a name and an address.")
        title = " ".join(str(item.get("title") or "").split())[:60]
        url = str(item.get("url") or "").strip()
        icon = str(item.get("icon") or "").strip()
        if not title:
            raise ValueError("Each web service needs a name.")
        try:
            u = urllib.parse.urlsplit(url)
            ok = u.scheme in ("http", "https") and bool(u.hostname) and u.port != 0
        except ValueError:  # bad port or IPv6 address
            ok = False
        if not ok or len(url) > 2000 or re.search(r"[\s\x00-\x1f\x7f<>\"\\\\]", url):
            raise ValueError(f"The address of {title} must be a full web address, such as https://192.168.1.10:8443/")
        if u.username is not None or u.password is not None:
            raise ValueError(f"The address of {title} must not contain a user name or password.")
        if icon and not icon.startswith("https://") and not re.fullmatch(r"[A-Za-z0-9._-]+", icon):
            raise ValueError(f"The icon of {title} must be an icon name or an https:// address of a PNG.")
        sid = str(item.get("id") or "")
        if not re.fullmatch(r"[0-9a-f]{12}", sid) or sid in seen:
            sid = os.urandom(6).hex()  # stable from now on, so desktop shortcuts survive a rename
        seen.add(sid)
        out.append({"id": sid, "title": title, "url": url, "icon": icon})
    return out


def write_atomic(path, data, mode=0o644):
    tmp = f"{path}.tmp{os.getpid()}"
    with open(tmp, "wb" if isinstance(data, bytes) else "w") as f:
        f.write(data)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


# ------------------------------------------------------------------ Docker API
class UnixConn(http.client.HTTPConnection):
    def __init__(self, timeout=30):
        super().__init__("localhost", timeout=timeout)

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        if self.timeout:
            self.sock.settimeout(self.timeout)
        self.sock.connect(DOCKER_SOCK)


def docker(path, method="GET", body=None, timeout=30):
    c = UnixConn(timeout=timeout)
    try:
        c.request(method, path, body=None if body is None else json.dumps(body),
                  headers={"Content-Type": "application/json"} if body is not None else {})
        r = c.getresponse()
        data = r.read()
    finally:
        c.close()
    if r.status not in (200, 201, 204):
        raise RuntimeError(f"Docker API {method} {path}: HTTP {r.status} {data[:200]!r}")
    return json.loads(data) if data.strip() else None


HELPER_IMAGE = "alpine:3"


def clear_dsm_cache():
    """DSM caches the main menu in /var/cache/js_config_parser and only rebuilds it when a
    package starts or stops. The package user may not delete it, but as a docker-group member
    it can ask Docker to: a throwaway container mounts /var/cache and removes that one folder."""
    try:
        docker(f"/images/{HELPER_IMAGE}/json")
    except RuntimeError:
        repo, tag = HELPER_IMAGE.split(":")
        docker(f"/images/create?fromImage={repo}&tag={tag}", "POST", timeout=300)
    c = docker("/containers/create", "POST", {
        "Image": HELPER_IMAGE, "Cmd": ["rm", "-rf", "/host-cache/js_config_parser"],
        "Labels": {"dsm.shortcut": "false", "com.centurylinklabs.watchtower.enable": "false"},
        "HostConfig": {"Binds": ["/var/cache:/host-cache"], "AutoRemove": True, "NetworkMode": "none"},
    })
    docker(f"/containers/{c['Id']}/start", "POST")
    log("asked DSM to rebuild its main menu")


def http_answers(port, path="/"):
    try:
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
        c.request("GET", path)
        status = c.getresponse().status
        c.close()
        return 100 <= status < 500
    except OSError:
        return False


def published(info):
    """Host ports published by a container, keyed by container port."""
    out = {}
    for k, v in (info["NetworkSettings"].get("Ports") or {}).items():
        if k.endswith("/tcp") and v:
            out[int(k.split("/")[0])] = int(v[0]["HostPort"])
    return out


def discover(settings):
    apps = {}
    exclude = {e.strip().lower() for e in settings["exclude"] if e.strip()}
    full = {c["Id"]: docker(f"/containers/{c['Id']}/json") for c in docker("/containers/json")}
    for info in full.values():
        name = info["Name"].lstrip("/")
        image = info["Config"]["Image"].lower()
        image_base = image.split("/")[-1].split(":")[0]
        labels = info["Config"].get("Labels") or {}
        if labels.get("dsm.shortcut", "").lower() in ("false", "0", "no"):
            continue
        if (name.lower() in exclude or image_base in exclude) and "dsm.shortcut.port" not in labels:
            continue

        mode = info["HostConfig"].get("NetworkMode", "")
        if mode.startswith("container:"):  # shares another container's network (e.g. a VPN)
            ref = mode.split(":", 1)[1]
            ports = published(next((i for cid, i in full.items() if cid.startswith(ref) or i["Name"].lstrip("/") == ref), None)
                              or docker(f"/containers/{ref}/json"))
        elif mode == "host":
            ports = None  # every port is already on the host
        else:
            ports = published(info)

        known = next((v for k, v in KNOWN.items() if k == name.lower() or k == image_base or k in image_base), None)
        port, path, title, icon = known or (None, "/", None, None)
        if port is not None and ports is not None:
            port = ports.get(port)  # map the app's container port to its published host port
        if labels.get("dsm.shortcut.port"):
            port = int(labels["dsm.shortcut.port"])
        if not port and ports and settings["probe_unknown_ports"]:
            port = next((p for p in sorted(set(ports.values())) if http_answers(p)), None)
        if not port:
            continue
        key = re.sub(r"[^A-Za-z0-9]", "_", name)
        apps[key] = {
            "title": labels.get("dsm.shortcut.title") or title or name.replace("-", " ").replace("_", " ").title(),
            "port": port,
            "path": labels.get("dsm.shortcut.path") or path or "/",
            "protocol": labels.get("dsm.shortcut.protocol", "http"),
            "icon": labels.get("dsm.shortcut.icon") or icon or re.sub(r"[^a-z0-9-]", "", name.lower()),
            "container": name,
        }
    return apps


def web_services(settings):
    """Shortcuts for web addresses that aren't containers, keyed apart from container names."""
    return {"web_" + w["id"]: {
        "kind": "web", "title": w["title"], "address": w["url"],
        "icon": w["icon"] or re.sub(r"[^a-z0-9]+", "-", w["title"].lower()).strip("-") or "web",
    } for w in settings["web_services"]}


def previous_containers():
    """Container apps from the last check, to keep their shortcuts while Docker can't be reached."""
    try:
        with open(STATUS) as f:
            apps = json.load(f).get("apps") or []
        return {a["key"]: {k: v for k, v in a.items() if k not in ("key", "enabled")}
                for a in apps if a.get("kind") != "web"}
    except (OSError, ValueError, KeyError, AttributeError):
        return {}


def menu_entry(key, app, icon, settings):
    entry = {"type": "url", "title": app["title"], "icon": icon, "urlTarget": "_dsc_" + key,
             "allUsers": bool(settings["all_users"])}
    if app.get("kind") == "web":  # a full address opens as is
        entry.update(desc=urllib.parse.urlsplit(app["address"]).netloc, url=app["address"])
    else:  # protocol, port and path on whatever host name DSM was opened with
        entry.update(desc=f"{app['container']} (Docker)", protocol=app["protocol"], port=str(app["port"]), url=app["path"])
    return entry


# ------------------------------------------------------------------ icons
def convert(*args):
    subprocess.run(["convert", *args], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def ensure_icon(key, app, settings):
    """DSM's icon service reads a size template (icons/<key>_{0}.png), so write every size."""
    icons = os.path.join(UI, "icons")
    os.makedirs(icons, exist_ok=True)
    tpl = f"icons/{key}_{{0}}.png"
    src_id = f"{app['icon']}|{settings['download_icons']}|{settings['icon_url']}"
    stamp = os.path.join(icons, f".{key}.src")
    have = all(os.path.exists(os.path.join(UI, tpl.format(n))) for n in SIZES)
    if have and os.path.exists(stamp) and open(stamp).read() == src_id:
        return tpl

    src = os.path.join(VAR, f"icon-{key}.png")
    ok = False
    if settings["download_icons"]:
        url = app["icon"] if app["icon"].startswith("https://") else settings["icon_url"].format(urllib.parse.quote(app["icon"]))
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "dsm-docker-apps"})
            with urllib.request.urlopen(req, timeout=15) as r:
                data = r.read(4 * 1024 * 1024)
            if data[:8] == b"\x89PNG\r\n\x1a\n":
                write_atomic(src, data)
                ok = True
        except Exception as e:
            log(f"icon for {app['title']} not downloaded ({e}); using a plain tile")
    if not ok:  # plain tile: the package icon, recoloured per app
        hue = int(hashlib.md5(app["title"].encode()).hexdigest(), 16) % 200
        convert(os.path.join(UI, "images", "fallback.png"), "-modulate", f"100,100,{hue}", src)
    for n in SIZES:
        dst = os.path.join(UI, tpl.format(n))
        convert(src, "-background", "none", "-resize", f"{n}x{n}", "-gravity", "center", "-extent", f"{n}x{n}",
                f"PNG32:{dst}.tmp")
        os.chmod(f"{dst}.tmp", 0o644)
        os.replace(f"{dst}.tmp", dst)
    write_atomic(stamp, src_id)
    os.remove(src)
    return tpl


def prune_icons(keys):
    icons = os.path.join(UI, "icons")
    for f in os.listdir(icons) if os.path.isdir(icons) else []:
        m = re.match(r"\.?(.+?)(_\d+\.png|\.src)$", f)
        if m and m.group(1) not in keys:
            os.remove(os.path.join(icons, f))


# ------------------------------------------------------------------ refresh
def settings_app():
    """The settings window, opened inside DSM by ui/dockerapps.js."""
    return {
        SETTINGS_APP: {
            "type": "app", "title": "Docker Apps Shortcuts", "desc": "Choose how Docker app shortcuts are kept up to date",
            "icon": "images/app_{0}.png", "allowMultiInstance": False,
            "allUsers": False, "grantPrivilege": "local", "depend": [],
        },
        SETTINGS_WINDOW: {"type": "lib", "title": "Docker Apps Shortcuts", "icon": "images/app_{0}.png", "depend": []},
    }


def refresh(reason):
    rev = settings_rev()  # before reading: a save in between must not look applied
    settings = load_settings()
    status = {"settings_rev": rev, "last_run": int(time.time()), "reason": reason, "apps": [], "error": None,
              "docker_access": os.access(DOCKER_SOCK, os.R_OK | os.W_OK)}
    try:
        try:
            apps = discover(settings)
        except Exception as e:  # web services don't need Docker, so carry on with them
            status["error"] = str(e)
            log("could not read containers:", e)
            apps = previous_containers()
        apps.update(web_services(settings))
        hidden = set(settings["hidden"])
        cfg = {"dockerapps.js": settings_app(), ".url": {}}
        for key, a in sorted(apps.items()):
            icon = ensure_icon(key, a, settings)  # hidden ones too: the settings window shows it
            if key not in hidden:
                cfg[".url"][PREFIX + key] = menu_entry(key, a, icon, settings)
        prune_icons(set(apps))
        text = json.dumps(cfg, indent=1, sort_keys=True)
        path = os.path.join(UI, "config")
        old = open(path).read() if os.path.exists(path) else ""
        if text != old:
            write_atomic(path, text)
            log("shortcuts updated:", ", ".join(a["title"] for k, a in apps.items() if k not in hidden) or "none")
            if settings["refresh_menu_cache"]:
                try:
                    clear_dsm_cache()
                except Exception as e:
                    log("could not refresh DSM's menu cache:", e)
        status["apps"] = [{"key": k, "enabled": k not in hidden, **a} for k, a in sorted(apps.items())]
        status["changed"] = text != old
    except Exception as e:
        status["error"] = str(e)
        log("refresh failed:", e)
    write_atomic(STATUS, json.dumps(status, indent=1))
    return status


def watch_events(wake):
    query = urllib.parse.quote(json.dumps({"type": ["container"], "event": ["start", "die", "destroy"]}))
    while True:
        if not load_settings()["watch_events"]:
            time.sleep(60)
            continue
        try:
            c = UnixConn(timeout=None)
            c.request("GET", "/events?filters=" + query)
            r = c.getresponse()
            while r.readline():
                wake.set()
        except Exception as e:
            log("event watch stopped:", e)
            time.sleep(30)


def daemon():
    os.makedirs(VAR, exist_ok=True)
    wake = threading.Event()
    threading.Thread(target=watch_events, args=(wake,), daemon=True).start()
    reason = "start"
    while True:
        refresh(reason)
        last_run, reason = time.time(), None
        while reason is None:
            time.sleep(3)
            if os.path.exists(TRIGGER):
                os.remove(TRIGGER)
                reason = "manual"
            elif wake.is_set():
                time.sleep(10)  # let a burst of container events settle
                wake.clear()
                reason = "container change"
            elif time.time() >= last_run + load_settings()["interval_minutes"] * 60:
                reason = "schedule"  # settings are re-read, so a new interval applies at once


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "once"
    if cmd == "daemon":
        daemon()
    else:
        print(json.dumps(refresh("manual"), indent=1))
