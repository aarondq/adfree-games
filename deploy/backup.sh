#!/bin/sh
# Consistent SQLite backup. Safe to run while the game server is up.
set -eu
DATA_DIR="${DATA_DIR:-/var/lib/judy-games}"
DEST_DIR="${1:-$DATA_DIR/backups}"
mkdir -p "$DEST_DIR"
STAMP=$(date +%Y%m%d-%H%M%S)
python3 - "$DATA_DIR/usage.sqlite" "$DEST_DIR/usage-$STAMP.sqlite" << 'PY'
import sqlite3, sys
src, dest = sys.argv[1], sys.argv[2]
source = sqlite3.connect(src)
target = sqlite3.connect(dest)
source.backup(target)
target.close()
source.close()
print(dest)
PY
