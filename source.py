#!/usr/bin/env python3
"""Update the Package Center source in docs/ (served by GitHub Pages) from a built .spk.

    ./build.sh 2.2.0-0001
    ./source.py dist/DockerApps-2.2.0-0001.spk "What changed in this version."

Then commit docs/ and push. DSM only offers an update when the version changes,
so a published version must not be rebuilt with different contents.
"""
import hashlib
import json
import os
import re
import sys
import tarfile

BASE = "https://nunofilipesantos.github.io/docker-apps-shortcuts-dsm/"
REPO = "https://github.com/NunoFilipeSantos/docker-apps-shortcuts-dsm"
DOCS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs")


def main(spk, changelog):
    with open(spk, "rb") as f:
        data = f.read()
    with tarfile.open(spk) as t:
        info = dict(re.findall(r'^(\w+)="(.*)"$', t.extractfile("INFO").read().decode(), re.M))
        icons = {n: t.extractfile(n).read() for n in ("PACKAGE_ICON.PNG", "PACKAGE_ICON_256.PNG")}
    name, version = info["package"], info["version"]
    md5 = hashlib.md5(data).hexdigest()

    index = os.path.join(DOCS, "index.json")
    if os.path.exists(index):
        with open(index) as f:
            old = json.load(f)["packages"][0]
        if old["version"] == version and old["md5"] != md5:
            sys.exit(f"{version} is already published with different contents. Build a new version instead.")

    os.makedirs(os.path.join(DOCS, "spk"), exist_ok=True)
    for f in os.listdir(os.path.join(DOCS, "spk")):  # only the newest; older ones are in Releases
        os.remove(os.path.join(DOCS, "spk", f))
    files = {f"spk/{name}-{version}.spk": data, "icon_64.png": icons["PACKAGE_ICON.PNG"],
             "icon_256.png": icons["PACKAGE_ICON_256.PNG"]}
    for path, content in files.items():
        with open(os.path.join(DOCS, path), "wb") as f:
            f.write(content)

    yes = lambda key: info.get(key) == "yes"
    entry = {
        "package": name, "version": version, "dname": info["displayname"], "desc": info["description"],
        "price": 0, "download_count": 0, "recent_download_count": 0,
        "link": f"{BASE}spk/{name}-{version}.spk", "size": len(data), "md5": md5,
        "thumbnail": [BASE + "icon_64.png", BASE + "icon_256.png"], "thumbnail_retina": [BASE + "icon_256.png"],
        "snapshot": [BASE + "settings.png"], "qinst": True, "qstart": True, "qupgrade": True,
        "depsers": None, "deppkgs": None, "conflictpkgs": None, "start": True, "startable": info.get("startable", "yes"),
        "maintainer": info["maintainer"], "maintainer_url": REPO, "distributor": info["maintainer"], "distributor_url": REPO,
        "support_url": REPO + "/issues", "changelog": changelog, "thirdparty": True,
        "category": 0, "subcategory": 0, "type": 0, "silent_install": yes("silent_install"),
        "silent_uninstall": yes("silent_uninstall"), "silent_upgrade": yes("silent_upgrade"), "auto_upgrade_from": None,
        "os_min_ver": info["os_min_ver"], "firmware": info["os_min_ver"], "beta": False,
    }
    with open(index, "w") as f:
        json.dump({"packages": [entry]}, f, indent=1)
        f.write("\n")
    print(f"{name} {version}: {entry['link']}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
