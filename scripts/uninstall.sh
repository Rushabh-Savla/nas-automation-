#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
source "$SCRIPT_DIR/common.sh"
UNIT_DIR="$HOME/.config/systemd/user"

for UNIT in batch-manager.timer batch-cleanup.timer batch-manager.service batch-cleanup.service; do
    systemctl --user disable --now "$UNIT" 2>/dev/null || true
done
systemctl --user daemon-reload || true

rm -f "$UNIT_DIR/batch-manager.timer" "$UNIT_DIR/batch-cleanup.timer" \
      "$UNIT_DIR/batch-manager.service" "$UNIT_DIR/batch-cleanup.service"
systemctl --user reset-failed 2>/dev/null || true

echo "Services removed."
echo "IMPORTANT: local workspace was NOT deleted: $ROOT"
echo "Config was NOT deleted: $CONF"
