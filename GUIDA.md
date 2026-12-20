# Guida passo passo

Questa guida ti porta da zero al bot acceso 24 ore su 24, gratis. Tempo totale: circa 1 ora, da fare una
volta sola. Ti serve:

- il **telefono** con Telegram;
- il **PC** con un browser (Chrome, Edge…);
- la **carta** per la verifica di Oracle (non viene addebitato nulla).

> 🔐 **Regola d'oro:** token, password e chiavi non si mandano a nessuno, nemmeno a Claude in chat. Si scrivono
> solo dove dice la guida.

---

## Passo 1 — Crea il bot Telegram (5 minuti)

1. In Telegram cerca **@BotFather** (con la spunta blu) e premi **Avvia**.
2. Scrivi `/newbot`.
3. Scegli un **nome**, ad esempio `Il mio Trading Bot`.
4. Scegli uno **username** che finisca con `bot`, ad esempio `trading_mario_bot`.
5. BotFather ti dà il **token** (tipo `123456789:AAH…`). Salvalo in una nota privata: ti servirà al passo 4.

Se il token finisce in mani sbagliate: su BotFather scrivi `/revoke`, scegli il bot e ricevi un token nuovo.

## Passo 2 — Il codice su GitHub (lo facciamo insieme in chat)

✅ Fatto: il codice è su `https://github.com/bnlgrl2007-ai/cryptobot` (pubblico: non contiene segreti,
token e chiavi stanno solo sul server).

## Passo 3 — Crea il server gratuito su Oracle Cloud (20-30 minuti)

### 3.1 Registrazione
1. Vai su **oracle.com/cloud/free** e premi **Start for free**.
2. Compila i dati. Come **Home Region** scegli **Italy Northwest (Milan)**. ⚠️ Non si può cambiare dopo:
   le risorse gratuite esistono solo nella regione di casa.
3. Inserisci la carta per la verifica. Può comparire un addebito temporaneo di prova, che viene annullato.
4. Attendi l'email di conferma, che può arrivare anche dopo qualche minuto.

### 3.2 Crea il server
1. Entra nella console di Oracle Cloud: menu ☰ → **Compute** → **Instances** → **Create instance**.
2. **Name:** `cryptobot`.
3. **Image:** premi *Change image* → **Ubuntu** → **Canonical Ubuntu 24.04**.
4. **Shape:** premi *Change shape*:
   - prima scelta: **Ampere → VM.Standard.A1.Flex** con **1 OCPU e 2 GB** di memoria (gratis).
     Non mettere più memoria: Oracle può spegnere i server gratuiti che usano meno del 20% della memoria
     e del processore per 7 giorni. Con 2 GB il bot (circa 0,6 GB con il sistema) resta sopra la soglia;
   - se dice *"Out of capacity"*: **Specialty and previous generation → VM.Standard.E2.1.Micro** (gratis anche questa).
     ⚠️ Su questa macchina la regola dei 7 giorni guarda solo il processore, che il bot usa poco:
     Oracle potrebbe spegnerla. Se ricevi un'email di Oracle su un'istanza "idle", scrivimi.
5. **Add SSH keys:** scegli **Generate a key pair for me** e premi **Save private key**.
   Salva il file (es. `cryptobot.key`) nella cartella **Documenti**. ⚠️ Senza questo file non potrai entrare
   nel server.
6. Premi **Create**. Dopo 1-2 minuti lo stato diventa **Running** (verde).
7. Copia il **Public IP address** (es. `132.145.xx.xx`).

### 3.3 Entra nel server dal PC (Windows)
1. Premi il tasto Windows, scrivi **PowerShell** e aprilo.
2. Scrivi (sostituendo l'IP con il tuo) e premi Invio:
   ```
   ssh -i $HOME\Documents\cryptobot.key ubuntu@132.145.xx.xx
   ```
3. Alla domanda `Are you sure you want to continue connecting` scrivi `yes`.
4. Sei dentro quando vedi una riga che finisce con `ubuntu@cryptobot:~$`.

Se compare *"UNPROTECTED PRIVATE KEY FILE"* incolla questi tre comandi in PowerShell e riprova:
```
icacls $HOME\Documents\cryptobot.key /inheritance:r
icacls $HOME\Documents\cryptobot.key /grant:r "$($env:USERNAME):(R)"
icacls $HOME\Documents\cryptobot.key /remove "Authenticated Users" "BUILTIN\Users" "Everyone"
```

> 📱 Senza PC puoi usare la **Cloud Shell** di Oracle dal browser del telefono (icona `>_` in alto nella console).
> In quel caso chiedimi i passaggi.

## Passo 4 — Installa il bot (un comando, 5-10 minuti)

Nel server (la finestra di PowerShell collegata) incolla questo comando:
```
git clone https://github.com/bnlgrl2007-ai/cryptobot.git ~/cryptobot && bash ~/cryptobot/deploy/install.sh
```
Lo script fa tutto da solo:
- aggiorna il server;
- installa Python e le librerie;
- ti chiede il **token Telegram** (incollalo e premi Invio);
- controlla i collegamenti;
- accende il bot e lo fa ripartire da solo a ogni riavvio.

Alla fine compare un riquadro come questo:
```
  Apri il TUO bot su Telegram e invia questo messaggio:
        /start 483920
```
Apri il tuo bot su Telegram e invia esattamente quel messaggio. Il bot risponde *"Abbinamento riuscito"*:
da quel momento obbedisce **solo a te**. 🎉

Puoi chiudere PowerShell: il bot continua a lavorare sul server.

## Passo 5 — Usare il bot

I pulsanti in basso nella chat:

| Pulsante | Cosa fa |
|---|---|
| 📊 Situazione | Valore, guadagno, confronto con Bitcoin, prossima analisi |
| 💼 Portafoglio | Cosa possiedi e quanto vale |
| 📈 Grafico | Andamento (7 giorni, 30 giorni, tutto) e composizione |
| 🧾 Operazioni | Ultime compravendite, ognuna con il suo perché |
| 🧠 Perché? | Il ragionamento del bot in questo momento |
| 🎓 Impara | Lezioni brevi: momentum, rischi, tasse… |
| ⚙️ Impostazioni | Rischio, notifiche, silenzio notturno, ora del report |
| 🛑 Emergenza | Pausa, oppure "vendi tutto e fermati" |

Altri comandi utili: `/pronto` (sei pronto per i soldi veri?), `/report`, `/esporta` (file delle operazioni
per le tasse), `/info` (stato tecnico).

**Cosa aspettarti:**
- un'analisi ogni 4 ore (alle 1, 5, 9, 13, 17 e 21 ora italiana d'inverno);
- un messaggio quando compra o vende;
- il riepilogo ogni sera alle 21:30;
- un report ogni domenica con il grafico;
- un controllo di salute il primo del mese.

Di notte (23-7) i messaggi normali aspettano il mattino; gli allarmi arrivano sempre.

## Passo 6 — Manutenzione (raramente)

Collegati al server come al passo 3.3, poi:

| Cosa vuoi fare | Comando |
|---|---|
| Il bot è acceso? | `sudo systemctl status cryptobot` |
| Vedere il registro in tempo reale | `journalctl -u cryptobot -f` (esci con Ctrl+C) |
| Aggiornare il bot a una nuova versione | `bash ~/cryptobot/deploy/update.sh` |
| Riavviarlo | `sudo systemctl restart cryptobot` |
| Rivedere il codice di abbinamento | `cd ~/cryptobot && .venv/bin/python -m cryptobot pair` |
| Ricominciare la simulazione da zero | `sudo systemctl stop cryptobot && cd ~/cryptobot && .venv/bin/python -m cryptobot reset && sudo systemctl start cryptobot` |

## Problemi frequenti

- **Il bot non risponde su Telegram:** controlla con `sudo systemctl status cryptobot` e guarda il registro
  con `journalctl -u cryptobot -n 50`. Se vedi *Unauthorized*, il token è sbagliato: correggilo con
  `nano ~/cryptobot/.env` (salva con Ctrl+O, Invio, Ctrl+X) e riavvia il bot.
- **"Questo è un bot privato":** non hai ancora fatto l'abbinamento (passo 4) oppure scrivi da un altro account.
- **Oracle dice "Out of capacity":** usa la shape E2.1.Micro, oppure riprova la A1 più tardi.
- **Ricevi l'avviso "Problema tecnico":** l'exchange non risponde. Il bot riprova da solo e ti avvisa quando
  torna tutto normale.

---

## Più avanti: passare ai soldi veri

Fallo **solo** quando `/pronto` mostra tutte le spunte verdi, e solo con soldi che puoi permetterti di perdere.
Lo faremo insieme passo per passo. In sintesi:

1. Apri un conto su **OKX** (licenza europea MiCA). Completa la verifica dell'identità e attiva la
   **verifica in due passaggi (2FA)**.
2. Prima di tutto prova il **conto demo** di OKX: ordini veri, soldi finti (`EXCHANGE_DEMO=true`).
3. Deposita i 100-200 € con un bonifico SEPA.
4. Crea una **chiave API** con permessi **Lettura + Trading**. ❌ **Mai "Prelievo"**: il bot rifiuta di
   partire se la chiave lo permette. Limita la chiave all'**IP del tuo server**.
5. Sul server scrivi le chiavi in `~/cryptobot/.env` e imposta `BOT_MODE=live`, `EXCHANGE_HOSTNAME=eea.okx.com`
   e la valuta `quote: EUR` (o `USDC`) in `config.yaml`. In Europa l'USDT non è più disponibile.
6. Al primo avvio il bot chiede di scrivere `HO CAPITO I RISCHI`.

**Tasse (Italia):** dal 2026 le plusvalenze sulle cripto sono tassate al 33%, senza franchigia, e vanno
dichiarate (quadri RT e RW). Con `/esporta` hai il file di tutte le operazioni per il commercialista.
Le regole cambiano: verifica sempre con un professionista.
