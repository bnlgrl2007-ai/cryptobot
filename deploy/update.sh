#!/usr/bin/env bash
# Aggiorna il bot all'ultima versione e lo riavvia. I tuoi dati restano.
set -euo pipefail
cd "$(dirname "$0")/.."
cp -f data/bot.db "data/backup-$(date +%Y%m%d-%H%M).db" 2>/dev/null || true
ls -1t data/backup-*.db 2>/dev/null | tail -n +8 | xargs -r rm -f
git pull --ff-only
.venv/bin/pip install -r requirements.txt -q
sudo systemctl restart cryptobot
sleep 3
sudo systemctl --no-pager status cryptobot | head -5
echo "✅ Aggiornato."
