# Docker Apps Shortcuts for Synology DSM

A small DSM 7 package that adds a main-menu shortcut, with a proper icon, for every web app you run in Container Manager, and keeps the list up to date by itself. You can also add shortcuts to any other web page, such as a virtual machine's remote desktop or your router.

Start a container with a web interface (Home Assistant, Nextcloud, Grafana, …) and it shows up in the DSM main menu. Stop or remove it and the shortcut goes away. Right-click any shortcut and choose **Add to desktop** to put it on the desktop.

![Settings](docs/settings.png)

## Features

- **Automatic:** finds running containers and their published web ports, including containers that share another container's network (for example behind a VPN container) and containers on the host network.
- **Other web services:** add any `http://` or `https://` address with a name and an icon.
- **Your choice:** untick a service to keep it out of the menu, and tick it to bring it back.
- **Configurable:** a **Docker Apps Shortcuts** app in the main menu opens as a DSM window and lets you choose:
  - how often it checks, from every 5 minutes to once a week
  - whether DSM's menu picks up changes right away
  - instant updates when a container starts or stops
  - containers to never show
  - whether all users or only administrators see the shortcuts
  - where icons come from, or no downloads at all
  - **Refresh now**
- **Light:** a single Python script using only the standard library and the ImageMagick that ships with DSM. No Docker image, no scheduled task, no root.
- **Icons:** fetched from [homarr-labs/dashboard-icons](https://github.com/homarr-labs/dashboard-icons) by default, resized to every size DSM uses. Apps without an icon get a coloured tile.

## Install

1. In DSM, open **Package Center → Settings → Package Sources**, choose **Add**, and enter any name and this address:

   ```
   https://nunofilipesantos.github.io/docker-apps-shortcuts-dsm/index.json
   ```

2. Open **Community** in Package Center and install **Docker Apps Shortcuts**. DSM warns that the package is from a third party. Accept to continue. New versions show up there as updates.

   To install by hand instead, download `DockerApps-<version>.spk` from Releases and use **Package Center → Manual Install**.
3. Let the package see your containers. Its service runs as the unprivileged user `DockerApps`, which must be in the `docker` group. Sign in over SSH as an administrator and run this once:

   ```bash
   sudo /usr/syno/sbin/synogroup --memberadd docker DockerApps
   ```

4. In Package Center, stop and run **Docker Apps Shortcuts**. Then open it from the main menu to check the settings.

Requires DSM 7.0 or later with Container Manager (or Docker).

## Adding a web service

Open **Docker Apps Shortcuts**, choose **Add web service**, and enter a name and a full address, such as `https://192.168.1.10:6080/` for a noVNC desktop. The icon is optional: use a name from the icon source (`novnc`) or the `https://` address of a PNG. Then choose **Save** and reload DSM.

A web service always opens the exact address you enter, while container shortcuts use whatever host name you opened DSM with. The address must work from the device you are browsing on. Don't put passwords in it.

If a new shortcut doesn't appear, reload the whole DSM page and look in the main menu. If it still isn't there, stop and run the package in Package Center.

## Showing and hiding services

Every service in the list has a tick. Untick it and save, and its shortcut leaves the main menu, but the service stays in the list so you can turn it back on. New containers start ticked. The choice follows the container's name, so it is kept while the container is stopped or updated.

To leave a container out of the list entirely, add it to **Never show** or give it the label `dsm.shortcut=false`.

## Customising a container

Containers that Docker Apps Shortcuts knows (see `KNOWN` in `dockerapps.py`) get the right port, path, name and icon automatically. For anything else, it uses the first published port that answers like a web page. You can override this with container labels:

| Label | Example | Meaning |
| --- | --- | --- |
| `dsm.shortcut` | `false` | Never show this container |
| `dsm.shortcut.port` | `8443` | Host port to open |
| `dsm.shortcut.path` | `/admin/` | Path after the port |
| `dsm.shortcut.protocol` | `https` | `http` (default) or `https` |
| `dsm.shortcut.title` | `My App` | Name in the main menu |
| `dsm.shortcut.icon` | `nextcloud` or `https://…/icon.png` | Icon name from the icon source, or a full PNG address |

Example in `docker-compose.yml`:

```yaml
services:
  myapp:
    image: example/myapp
    ports: ["8443:443"]
    labels:
      dsm.shortcut.port: "8443"
      dsm.shortcut.protocol: https
      dsm.shortcut.title: My App
```

## How it works

DSM builds its main menu from the `config` file in each package's UI folder, and it only serves app icons stored inside a package's own folder. Docker Apps Shortcuts runs a small service that:

1. reads the running containers from the Docker socket
2. works out the web address of each one
3. downloads and resizes the icons into its own `ui/icons` folder
4. adds your web services, leaves out anything unticked, and rewrites `ui/config`

Settings live in `/var/packages/DockerApps/var/settings.json` and are kept across upgrades. Logs are in `/var/packages/DockerApps/var/dockerapps.log`.

DSM caches its main menu and normally rebuilds it only when a package starts or stops. The package user isn't allowed to clear that cache, but as a member of the `docker` group it can ask Docker to: after each change it runs a throwaway `alpine` container that removes `/var/cache/js_config_parser`. Reload DSM in your browser to see the new menu. You can turn this off in Settings, in which case changes appear after the next DSM restart.

## Build

```bash
./build.sh            # writes dist/DockerApps-2.2.0-0001.spk
./build.sh 2.3.0-0001 # a specific version
```

Only `sh` and `tar` are needed.

To publish a version in the package source, run `./source.py dist/DockerApps-<version>.spk "What changed"`, then commit and push `docs/`. GitHub Pages serves it.

## Uninstall

Remove **Docker Apps Shortcuts** in Package Center. Its shortcuts and icons go with it. To undo the setup step:

```bash
sudo /usr/syno/sbin/synogroup --memberdel docker DockerApps
```

## Security

Members of the `docker` group can control Docker, which is effectively full control of the NAS. The package reads container information and, if enabled, starts a short-lived helper container to clear DSM's menu cache, but you are trusting its code with that access. Read `package/target/bin/dockerapps.py` before installing. The settings window checks that you are a DSM administrator. The shortcut list itself (names, ports and web service addresses) is a file that DSM serves without a sign-in, so anyone who can reach your DSM address can read it.

## License

[MIT](LICENSE). Not affiliated with Synology. App icons belong to their respective projects.
