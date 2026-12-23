#!/bin/sh
# Install Judy's Games as a systemd service on Debian/Ubuntu.
# Run as root from the repository checkout.
set -eu
if [ "$(id -u)" -ne 0 ]; then
  echo "Run as root: sudo sh deploy/install.sh" >&2
  exit 1
fi
ROOT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
apt-get update
apt-get install -y python3
id judy >/dev/null 2>&1 || useradd --system --home /var/lib/judy-games --shell /usr/sbin/nologin judy
mkdir -p /opt/judy-games /var/lib/judy-games
cp -a "$ROOT/index.html" "$ROOT/mahjong.html" "$ROOT/tilematch.html" "$ROOT/solitaire.html" "$ROOT/balloons.html" \
  "$ROOT/fun.js" "$ROOT/track.js" "$ROOT/sw.js" "$ROOT/stats.html" "$ROOT/manifest.webmanifest" "$ROOT/server.py" \
  /opt/judy-games/
rm -rf /opt/judy-games/icons
cp -a "$ROOT/icons" /opt/judy-games/icons
chown -R root:root /opt/judy-games
chown -R judy:judy /var/lib/judy-games
if [ ! -f /etc/judy-games.env ]; then
  umask 077
  printf 'STATS_PASSCODE=\n' > /etc/judy-games.env
fi
cp "$ROOT/deploy/judy-games.service" /etc/systemd/system/judy-games.service
systemctl daemon-reload
systemctl enable --now judy-games
systemctl --no-pager --full status judy-games || true
echo "Open http://<container-ip>:8080/  and  http://<container-ip>:8080/stats"
