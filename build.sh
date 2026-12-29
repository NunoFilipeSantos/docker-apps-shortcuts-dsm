#!/bin/sh
# Build DockerApps-<version>.spk from ./package. Needs only sh and tar.
set -e
VERSION="${1:-2.1.0-0001}"
cd "$(dirname "$0")"
OUT="$PWD/dist"; WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
export COPYFILE_DISABLE=1   # no macOS ._ files in the archive

cp -R package/target "$WORK/target"
find "$WORK/target" -name '__pycache__' -prune -exec rm -rf {} + ; find "$WORK/target" -name '.DS_Store' -delete
chmod 755 "$WORK/target/bin/dockerapps.py" "$WORK/target/ui/index.cgi"
tar -czf "$WORK/package.tgz" -C "$WORK/target" .

cat > "$WORK/INFO" <<INFO
package="DockerApps"
version="$VERSION"
os_min_ver="7.0-40000"
arch="noarch"
displayname="Docker Apps Shortcuts"
description="Adds a main-menu shortcut, with its icon, for every web app running in Container Manager and for other web addresses you add, and keeps the list up to date. Open Docker Apps Shortcuts to choose what it shows."
maintainer="dsm-docker-apps contributors"
dsmuidir="ui"
dsmappname="SYNO.SDS.DockerApps.Settings"
thirdparty="yes"
startable="yes"
ctl_stop="yes"
silent_upgrade="yes"
checksum="$(md5 -q "$WORK/package.tgz" 2>/dev/null || md5sum "$WORK/package.tgz" | cut -d' ' -f1)"
INFO

cp -R package/scripts package/conf package/PACKAGE_ICON.PNG package/PACKAGE_ICON_256.PNG "$WORK/"
chmod 755 "$WORK/scripts" "$WORK/scripts/"* "$WORK/conf"; chmod 644 "$WORK/conf/"* "$WORK/INFO" "$WORK/package.tgz" "$WORK/"*.PNG
mkdir -p "$OUT"
tar -cf "$OUT/DockerApps-$VERSION.spk" -C "$WORK" INFO package.tgz scripts conf PACKAGE_ICON.PNG PACKAGE_ICON_256.PNG
echo "$OUT/DockerApps-$VERSION.spk"
