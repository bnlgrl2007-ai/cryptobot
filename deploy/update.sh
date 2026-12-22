#!/usr/bin/env bash
# Aggiorna il bot all'ultima versione e lo riavvia. I tuoi dati restano.
set -euo pipefail
cd "$(dirname "$0")/.."
# copia fatta da SQLite: include anche i dati più recenti, non ancora nel file principale
if [ -f data/bot.db ]; then
  .venv/bin/python -c 'import sys; from cryptobot.store import Store; Store("data/bot.db").backup(sys.argv[1])' \
    "data/backup-$(date +%Y%m%d-%H%M).db"
fi
ls -1t data/backup-*.db 2>/dev/null | tail -n +8 | xargs -r rm -f
git pull --ff-only
.venv/bin/pip install -r requirements.txt -q
sudo systemctl restart cryptobot
sleep 3
sudo systemctl --no-pager status cryptobot | head -5
echo "✅ Aggiornato."
