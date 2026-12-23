# Deploy Judy's Games on the home server

The existing game files stay exactly as they are, so the current games and the GitHub Pages site keep working. A small Python 3 server (standard library only) serves those same files, adds the tracker only when it serves a page, records usage in SQLite, and hosts the private stats page. This fits a Debian or Ubuntu LXC on the Proxmox host: one process, well under 256 MB RAM, and a few megabytes of disk.

Tracking and `/stats` run only on this home-server deployment.

Recommended address: pick a free LAN IP, for example `10.20.30.50`. The Windows lab VMs already use `.241`–`.243`, and the Proxmox host is `.240`.

## 1. Create the LXC

On the Proxmox host, adjust the template and storage names to match `pveam list local` and `pvesm status`.

```sh
pct create 150 local:vztmpl/debian-12-standard_12.7-1_amd64.tar.zst \
  --hostname judy-games \
  --memory 512 --swap 256 --cores 1 \
  --rootfs local-lvm:4 \
  --net0 name=eth0,bridge=vmbr0,ip=10.20.30.50/24,gw=10.20.30.1 \
  --nameserver 10.20.30.1 \
  --unprivileged 1 --onboot 1 --start 1
pct enter 150
```

512 MB is comfortable. The service is capped at 256 MB.

## 2. Install

Inside the container:

```sh
apt-get update
apt-get install -y git python3
git clone https://github.com/aarondq/adfree-games.git /opt/judy-games-src
cd /opt/judy-games-src
git checkout main
sh deploy/install.sh
```

Until this change is merged, check out the deployment branch instead of `main`.

Set a stats passcode, then restart:

```sh
nano /etc/judy-games.env
# STATS_PASSCODE=choose-a-private-passcode
systemctl restart judy-games
```

Open:

- Games: `http://10.20.30.50:8080/`
- Stats (not linked from the game menu): `http://10.20.30.50:8080/stats`

On the tablet, open the games URL and use the browser's Add to Home Screen if you want a full-screen icon. The service worker keeps the games playable if the tablet briefly loses the LAN. Usage events wait in the tablet and upload when the server is reachable again.

## 3. Update without losing stats

Saved usage lives in `/var/lib/judy-games/usage.sqlite`, outside the app directory.

```sh
cd /opt/judy-games-src
git pull
sh deploy/install.sh
```

`install.sh` replaces the program files and restarts the service. It does not delete `/var/lib/judy-games`.

## 4. Back up the database

```sh
sh /opt/judy-games-src/deploy/backup.sh
```

That writes a consistent copy under `/var/lib/judy-games/backups/` while the server keeps running. Copy that file off the container if you want a second copy.

Restore by stopping the service, putting the backup at `/var/lib/judy-games/usage.sqlite`, and starting the service again:

```sh
systemctl stop judy-games
cp /var/lib/judy-games/backups/usage-YYYYMMDD-HHMMSS.sqlite /var/lib/judy-games/usage.sqlite
chown judy:judy /var/lib/judy-games/usage.sqlite
systemctl start judy-games
```

## 5. Reverse proxy or Tailscale

The server listens on `0.0.0.0:8080` and speaks plain HTTP. For play from another house, put Tailscale on the LXC or on a reverse proxy and open the Tailscale address. If a reverse proxy terminates HTTPS, forward `/` to `http://10.20.30.50:8080` and leave the site at the root of that hostname so the game links, service worker, and stats cookie stay on one origin.

## Optional: Docker Compose

Use this only if the LXC already runs Docker. The systemd install above is the lighter choice on this host.

```sh
cd /opt/judy-games-src
STATS_PASSCODE=choose-a-private-passcode docker compose up -d --build
```

The named volume `judy-data` keeps the SQLite database across rebuilds. Back it up with:

```sh
docker compose exec games python3 -c "import sqlite3; s=sqlite3.connect('/data/usage.sqlite'); d=sqlite3.connect('/data/usage-backup.sqlite'); s.backup(d); d.close(); s.close()"
```

## What gets recorded

The tablet sends local events only to this server: page open, session start and end, visible play time, games started, wins, tile-match losses, and score. There are no ads, no third-party analytics, and no popups. These games have no difficulty setting, so none is stored.
