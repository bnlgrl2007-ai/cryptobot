#!/usr/bin/env bash
# Crea il server Oracle "Always Free" (Ampere A1: 1 OCPU, 2 GB) e riprova da solo
# finché Oracle non ha posto libero ("Out of host capacity").
#
# Si usa dentro Oracle Cloud Shell (icona >_ in alto a destra nella console):
#   curl -fsSL https://raw.githubusercontent.com/bnlgrl2007-ai/cryptobot/main/deploy/oracle-crea-server.sh -o crea.sh && bash crea.sh
#
# Prende chiave SSH, immagine (Ubuntu 24.04) e rete dallo stack "cryptobot-a1"
# salvato dalla pagina di creazione del server; se manca, le cerca da solo.
# Non crea mai un secondo server: se ce n'è già uno, mostra il suo indirizzo IP.
#
# Su GitHub Actions (.github/workflows/crea-server.yml) gira a turni di DURATA secondi,
# non scrive l'indirizzo IP (i log del repository sono pubblici) e segnala "creato=si".
set -u

NOME="cryptobot"
SHAPE="VM.Standard.A1.Flex"
OCPU=1
RAM_GB=2
STACK_NOME="cryptobot-a1"
SUBNET_NOME="public subnet-cryptobot-vcn"
ATTESA="${ATTESA:-60}"                 # secondi tra un tentativo e l'altro
ATTESA_LENTA="${ATTESA_LENTA:-300}"    # se Oracle chiede di rallentare
ATTESA_ERRORE="${ATTESA_ERRORE:-120}"  # dopo un errore temporaneo
DURATA="${DURATA:-0}"                  # 0 = continua finché non riesce
GITHUB="${GITHUB_ACTIONS:-}"

C="${OCI_TENANCY:-}"
if [ -z "$C" ]; then
  echo "Questo script va lanciato dentro Oracle Cloud Shell."
  exit 1
fi
LAVORO=$(mktemp -d)
trap 'rm -rf "$LAVORO"' EXIT

# Stampa l'id del server "cryptobot" se esiste già (acceso, spento o in creazione).
server_esistente() {
  oci compute instance list --compartment-id "$C" --display-name "$NOME" --all 2>/dev/null |
    python3 -c '
import json, sys
try:
    dati = json.load(sys.stdin).get("data", [])
except Exception:
    dati = []
for s in dati:
    if s.get("lifecycle-state") not in ("TERMINATED", "TERMINATING"):
        print(s["id"])
        break
'
}

mostra_ip() {
  if [ -n "$GITHUB" ]; then
    [ -n "${GITHUB_OUTPUT:-}" ] && echo "creato=si" >> "$GITHUB_OUTPUT"
    echo "SERVER PRONTO! L'indirizzo IP è nella console Oracle: Compute -> Instances -> $NOME."
    return
  fi
  echo "Aspetto che il server si accenda (1-3 minuti)..."
  oci compute instance get --instance-id "$1" --wait-for-state RUNNING \
    --max-wait-seconds 600 >/dev/null 2>&1
  IP=$(oci compute instance list-vnics --instance-id "$1" \
    --query 'data[0]."public-ip"' --raw-output 2>/dev/null)
  echo
  echo "=================================================="
  echo "   SERVER PRONTO!"
  echo "   Indirizzo IP:  ${IP:-(non ancora visibile, rilancia: bash crea.sh)}"
  echo "=================================================="
  echo "Scrivi questo indirizzo a Claude."
}

echo "== Preparazione =="

ESISTE=$(server_esistente)
if [ -n "$ESISTE" ]; then
  echo "Il server \"$NOME\" esiste già: non ne creo un altro."
  mostra_ip "$ESISTE"
  exit 0
fi

# Impostazioni salvate nello stack (quelle scelte nella pagina "Create instance").
TESTO=""
STACK=$(oci resource-manager stack list --compartment-id "$C" --display-name "$STACK_NOME" \
  --query 'data[0].id' --raw-output 2>/dev/null)
if [[ "$STACK" == ocid1.* ]]; then
  if oci resource-manager stack get-stack-tf-config --stack-id "$STACK" \
       --file "$LAVORO/stack.zip" >/dev/null 2>&1; then
    TESTO=$(python3 -c '
import sys, zipfile
z = zipfile.ZipFile(sys.argv[1])
for n in z.namelist():
    print(z.read(n).decode("utf-8", "ignore"))
' "$LAVORO/stack.zip" 2>/dev/null)
  fi
  TESTO="$TESTO
$(oci resource-manager stack get --stack-id "$STACK" 2>/dev/null)"
fi

# 1) Chiave SSH pubblica: dallo stack, oppure da un file .pub caricato in Cloud Shell.
CHIAVE=$(printf '%s\n' "$TESTO" | grep -oE 'ssh-(rsa|ed25519) [A-Za-z0-9+/]+=*' | head -1)
if [ -z "$CHIAVE" ]; then
  for f in $(ls -t "$HOME"/*.pub 2>/dev/null); do
    CHIAVE=$(grep -oE 'ssh-(rsa|ed25519) [A-Za-z0-9+/]+=*' "$f" | head -1)
    [ -n "$CHIAVE" ] && break
  done
fi
if [ -z "$CHIAVE" ]; then
  echo "Non trovo la chiave SSH pubblica."
  echo "Carica in Cloud Shell il file ssh-key-....key.pub scaricato sul PC"
  echo "(menu della finestra Cloud Shell -> Upload) e rilancia: bash crea.sh"
  exit 1
fi
printf '%s\n' "$CHIAVE" > "$LAVORO/chiave.pub"

# 2) Immagine Ubuntu 24.04 per processori Ampere (aarch64).
IMG=$(printf '%s\n' "$TESTO" | grep -oE 'ocid1\.image\.[a-z0-9.-]+' | head -1)
if [ -z "$IMG" ]; then
  IMG=$(oci compute image list --compartment-id "$C" --operating-system "Canonical Ubuntu" \
    --operating-system-version "24.04" --shape "$SHAPE" --sort-by TIMECREATED \
    --sort-order DESC --limit 1 --query 'data[0].id' --raw-output 2>/dev/null)
fi
IMG_NOME=$(oci compute image get --image-id "$IMG" --query 'data."display-name"' \
  --raw-output 2>/dev/null)

# 3) Rete pubblica creata con il VCN Wizard.
SUBNET=$(printf '%s\n' "$TESTO" | grep -oE 'ocid1\.subnet\.[a-z0-9.-]+' | head -1)
if [ -z "$SUBNET" ]; then
  SUBNET=$(oci network subnet list --compartment-id "$C" --display-name "$SUBNET_NOME" \
    --query 'data[0].id' --raw-output 2>/dev/null)
fi

# 4) Zona del data center (Milano ne ha una sola).
AD=$(oci iam availability-domain list --compartment-id "$C" \
  --query 'data[0].name' --raw-output 2>/dev/null)

echo "  chiave SSH: trovata (${CHIAVE:0:12}...)"
echo "  immagine:   ${IMG_NOME:-NON TROVATA}"
echo "  rete:       $([[ "$SUBNET" == ocid1.subnet* ]] && echo trovata || echo NON TROVATA)"
echo "  zona:       ${AD:-NON TROVATA}"
if [[ "$IMG" != ocid1.image* || "$SUBNET" != ocid1.subnet* || -z "$AD" ]]; then
  echo "Manca qualcosa: manda una foto di questa schermata a Claude."
  exit 1
fi

echo
echo "== Tentativi (lascia aperta questa finestra; per fermare: Ctrl + C) =="
i=0
INIZIO=$(date +%s)
# Aspetta $1 secondi; se il turno finirebbe prima, chiude subito invece di restare acceso a vuoto.
pausa() {
  if [ "$DURATA" -gt 0 ] && [ $(( $(date +%s) - INIZIO + $1 )) -ge "$DURATA" ]; then
    echo "Nessun posto libero in questo turno: si riprova al prossimo."
    exit 0
  fi
  sleep "$1"
}
while true; do
  i=$((i + 1))
  ORA=$(date +%H:%M)
  ID=$(oci --no-retry compute instance launch \
        --compartment-id "$C" \
        --availability-domain "$AD" \
        --display-name "$NOME" \
        --shape "$SHAPE" \
        --shape-config "{\"ocpus\": $OCPU, \"memoryInGBs\": $RAM_GB}" \
        --image-id "$IMG" \
        --subnet-id "$SUBNET" \
        --assign-public-ip true \
        --ssh-authorized-keys-file "$LAVORO/chiave.pub" \
        --query 'data.id' --raw-output 2>"$LAVORO/errore")
  RC=$?
  if [ "$RC" -eq 0 ]; then
    echo "$ORA  tentativo $i: SERVER CREATO!"
    mostra_ip "$ID"
    exit 0
  fi

  ERR=$(cat "$LAVORO/errore")
  if grep -qi 'capacity' <<<"$ERR"; then
    echo "$ORA  tentativo $i: posto esaurito, riprovo tra $((ATTESA / 60)) minuto"
    pausa "$ATTESA"
  elif grep -qiE 'TooManyRequests|"status": 429' <<<"$ERR"; then
    echo "$ORA  tentativo $i: Oracle chiede di rallentare, aspetto $((ATTESA_LENTA / 60)) minuti"
    pausa "$ATTESA_LENTA"
  elif grep -qiE '"status": 5[0-9][0-9]|timed? ?out|Connection|RequestException' <<<"$ERR"; then
    echo "$ORA  tentativo $i: errore temporaneo di Oracle, riprovo tra $((ATTESA_ERRORE / 60)) minuti"
    pausa "$ATTESA_ERRORE"
    # Se nel frattempo il server è stato creato comunque, non ne faccio un secondo.
    ESISTE=$(server_esistente)
    if [ -n "$ESISTE" ]; then
      mostra_ip "$ESISTE"
      exit 0
    fi
  else
    echo "$ORA  tentativo $i: ERRORE DIVERSO, mi fermo. Manda una foto a Claude:"
    grep -E '"code"|"message"|"status"|Error|rror:' <<<"$ERR" | head -6
    [ -s "$LAVORO/errore" ] || echo "  (nessun messaggio)"
    exit 1
  fi
done
