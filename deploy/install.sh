#!/usr/bin/env bash
# Installazione automatica del bot su un server Ubuntu (es. Oracle Cloud Always Free).
# Uso:  bash install.sh  (oppure tramite il comando indicato nella GUIDA)
set -euo pipefail

REPO_URL="${REPO_URL:-}"
DIR="${BOT_DIR:-$HOME/cryptobot}"
say() { printf "\n\033[1;34m==> %s\033[0m\n" "$*"; }

say "1/7 Aggiornamento del sistema e strumenti necessari"
sudo apt-get update -y
sudo apt-get install -y python3 python3-venv python3-pip git curl

say "2/7 Memoria di scorta (utile sui server piccoli)"
MEM=$(free -m | awk '/Mem:/{print $2}')
if [ "$MEM" -lt 2000 ] && ! sudo swapon --show | grep -q /swapfile; then
  sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi
sudo timedatectl set-timezone Europe/Rome || true

say "3/7 Download del bot"
if [ -d "$DIR/.git" ]; then
  git -C "$DIR" pull --ff-only
elif [ -n "$REPO_URL" ]; then
  git clone "$REPO_URL" "$DIR"
elif [ -f "$(dirname "$0")/../cryptobot/__main__.py" ]; then
  DIR="$(cd "$(dirname "$0")/.." && pwd)"
else
  echo "Indica l'indirizzo del codice: REPO_URL=https://github.com/... bash install.sh"; exit 1
fi
cd "$DIR"

say "4/7 Installazione delle librerie Python (qualche minuto)"
python3 -m venv .venv
.venv/bin/pip install --upgrade pip -q
.venv/bin/pip install -r requirements.txt -q

say "5/7 Configurazione"
if [ ! -f .env ]; then
  cp .env.example .env
  chmod 600 .env
  echo "Incolla qui il TOKEN del tuo bot Telegram (quello dato da @BotFather) e premi Invio:"
  read -r TOKEN < /dev/tty
  TOKEN="$(echo "$TOKEN" | tr -d '[:space:]')"
  sed -i "s|^TELEGRAM_TOKEN=.*|TELEGRAM_TOKEN=${TOKEN}|" .env
fi
mkdir -p data

say "6/7 Controllo dei collegamenti"
.venv/bin/python -m cryptobot check || { echo "Controllo fallito: rileggi la GUIDA (sezione 'Problemi')"; exit 1; }

say "7/7 Avvio automatico (anche dopo i riavvii del server)"
sed -e "s|__USER__|$USER|g" -e "s|__DIR__|$DIR|g" deploy/cryptobot.service | sudo tee /etc/systemd/system/cryptobot.service >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable --now cryptobot
sleep 5
.venv/bin/python -m cryptobot pair

printf "\n\033[1;32m✅ Installazione completata! Il bot è acceso e lavora 24 ore su 24.\033[0m\n"
echo "Comandi utili:  sudo systemctl status cryptobot   |   journalctl -u cryptobot -f   |   bash deploy/update.sh"
