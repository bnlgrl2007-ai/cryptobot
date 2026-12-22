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
5. BotFather ti dà il **token** (tipo `123456789:AAH…`). Lascialo lì, nella chat con BotFather: lo copierai
   al passo 4. Non inoltrarlo a nessuno.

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

### 3.2 Crea la rete (una volta sola)
La pagina di creazione del server non riesce a dare l'indirizzo pubblico a una rete nuova: la rete va
creata prima, con la procedura guidata.
1. Nella barra di ricerca della console scrivi **VCN Wizard** → **Create VCN with Internet Connectivity**.
2. **VCN name:** `cryptobot-vcn`. Il resto lascialo com'è → **Next** → **Create**.
3. Aspetta che tutte le righe dicano **Done**.

### 3.3 Crea il server
1. Apri https://cloud.oracle.com/compute/instances/create?region=eu-milan-1
2. **Name:** `cryptobot`.
3. **Image and shape:**
   - **Change image** → **Ubuntu** → **Canonical Ubuntu 24.04** (non "Minimal");
   - **Change shape** → **Ampere** → **VM.Standard.A1.Flex**; apri la freccia ▸ e metti **1 OCPU** e
     **2 GB** di memoria. Non di più: Oracle può spegnere i server gratuiti che per 7 giorni usano meno del
     20% di processore, rete e memoria. Con 2 GB il bot (circa 0,6 GB con il sistema) resta sopra la soglia.
4. **Security:** lascia tutto spento.
5. **Networking:** *Select existing virtual cloud network* → `cryptobot-vcn`; *Select existing subnet* →
   **public subnet-cryptobot-vcn** (non la "private"); attiva **Automatically assign public IPv4 address**.
6. **Add SSH keys:** *Generate a key pair for me* → premi **Download private key** e **Download public key**.
   ⚠️ Senza la chiave privata non potrai entrare nel server: non perderla.
7. **Storage:** non toccare niente. **Review** → controlla 1 OCPU e 2 GB → **Create**.
8. Dopo 1-2 minuti lo stato diventa **Running** (verde). Copia il **Public IP address**.

### 3.4 Se dice "Out of capacity"
Vuol dire che a Milano le macchine gratuite sono finite in quel momento: non è un errore tuo e non si
paga niente. I posti si liberano a ondate.
1. Nel **Review**, invece di *Create*, premi **Save as stack** → nome `cryptobot-a1` → **Create**
   (non serve premere *Apply*: lo stack conserva solo le tue scelte, compresa la chiave SSH).
2. Apri la **Cloud Shell** (icona *Developer tools* in alto a destra → *Cloud Shell*) e incolla:
   ```bash
   curl -fsSL https://raw.githubusercontent.com/bnlgrl2007-ai/cryptobot/main/deploy/oracle-crea-server.sh -o crea.sh && bash crea.sh
   ```
   Lo script prende dallo stack chiave, immagine e rete, poi chiede il server **direttamente** ogni
   minuto finché Oracle non ha posto. Ogni riga dice com'è andata: *posto esaurito* è normale; se Oracle
   chiede di rallentare aspetta 5 minuti da solo; con un errore sconosciuto si ferma e lo mostra.
   Non crea mai un secondo server. Se la Cloud Shell si chiude per inattività, riaprila e scrivi
   `bash crea.sh`. Alla fine compare **SERVER PRONTO!** con l'indirizzo IP.

   ⚠️ Non usare il pulsante *Apply* dello stack in un ciclo automatico: Oracle accetta pochissimi
   tentativi su quella strada e risponde *TooManyRequests*.

### 3.4-bis Tentativi anche a PC spento (con GitHub)
Se il posto non arriva in giornata, i tentativi li fa GitHub due volte all'ora, giorno e notte, gratis.
Sono volutamente pochi: GitHub vieta di tenere occupati i suoi computer in modo sproporzionato.
Per farlo GitHub ha bisogno di una **chiave API** di Oracle. 🔒 Permette di fare tutto nel tuo
account Oracle, quindi è come una password: va solo nei
"secrets" di GitHub, mai in chat, nemmeno a Claude.

**A. Crea la chiave su Oracle (dal PC)**
1. Nella console Oracle, in alto a destra, icona del profilo → **My profile** (o *User settings*).
2. Sezione **Tokens and keys** (o *API keys*) → **Add API key**.
3. Scegli **Generate API key pair** → **Download private key** (scarica un file `...private.pem`) →
   **Add**.
4. Compare il riquadro **Configuration file preview**: premi **Copy**.

**B. Mettila nei secrets di GitHub**
1. Apri `https://github.com/bnlgrl2007-ai/cryptobot/settings/secrets/actions` →
   **New repository secret**.
2. *Name*: `OCI_CONFIG` → *Secret*: incolla (Ctrl+V) il testo copiato al punto A4 → **Add secret**.
3. Apri il file `...private.pem` (tasto destro → *Apri con* → *Blocco note*), premi Ctrl+A e Ctrl+C.
4. Di nuovo **New repository secret** → *Name*: `OCI_KEY` → *Secret*: Ctrl+V → **Add secret**.

**C. Accendi i tentativi**
1. Ferma la Cloud Shell (Ctrl + C): basta un metodo alla volta.
2. Apri `https://github.com/bnlgrl2007-ai/cryptobot/actions` → a sinistra **Crea server Oracle** →
   **Run workflow** → **Run workflow**. Poi riparte da solo due volte all'ora.
3. Ogni giro è una riga nella lista: ✅ verde = giro finito (posto esaurito, si riprova), ❌ rossa =
   errore da guardare con Claude. I log sono pubblici, per questo non mostrano l'indirizzo IP.
4. Quando un giro scrive **SERVER PRONTO!**, l'automazione si spegne da sola. L'IP lo trovi in
   Oracle → *Compute* → *Instances* → `cryptobot`.

**D. Dopo: butta via la chiave** (non serve più)
1. Oracle → *My profile* → *Tokens and keys* → sulla chiave **⋮** → **Delete**.
2. GitHub → la pagina dei secrets del punto B1 → cancella `OCI_CONFIG` e `OCI_KEY`.
3. Cancella il file `...private.pem` da *Download*.

Non premere "Upgrade" per avere più posti: non è garantito che serva e il conto diventerebbe a pagamento.

### 3.5 Entra nel server dal PC (Windows)
1. Premi il tasto Windows, scrivi **PowerShell** e aprilo.
2. Questi comandi copiano la chiave scaricata più recente in un posto sicuro (`.ssh` nella tua cartella
   utente) e la proteggono. Incollali e premi Invio:
   ```powershell
   New-Item -ItemType Directory -Force "$HOME\.ssh" | Out-Null
   Get-ChildItem "$HOME\Downloads\ssh-key-*.key" | Sort-Object LastWriteTime | Select-Object -Last 1 | Copy-Item -Destination "$HOME\.ssh\cryptobot.key"
   icacls "$HOME\.ssh\cryptobot.key" /inheritance:r /grant:r "$($env:USERNAME):(R)"
   ```
3. Entra nel server (sostituisci l'IP con il tuo):
   ```powershell
   ssh -i "$HOME\.ssh\cryptobot.key" ubuntu@132.145.xx.xx
   ```
4. Alla domanda `Are you sure you want to continue connecting` scrivi `yes`.
5. Sei dentro quando vedi una riga che finisce con `ubuntu@cryptobot:~$`.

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

Collegati al server come al passo 3.5, poi:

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
- **Oracle dice "Out of capacity":** segui il passo 3.4, lo script riprova da solo.
- **Ricevi l'avviso "Problema tecnico":** l'exchange non risponde. Il bot riprova da solo e ti avvisa quando
  torna tutto normale.

---

## Più avanti: passare ai soldi veri

Fallo **solo** quando `/pronto` mostra tutte le spunte verdi, e solo con soldi che puoi permetterti di perdere.
Lo faremo insieme passo per passo. In sintesi:

1. Apri un conto su **OKX** (licenza europea MiCA). Completa la verifica dell'identità e attiva la
   **verifica in due passaggi (2FA)**.
2. Prima di tutto prova il **conto demo** di OKX: ordini veri, soldi finti (`BOT_MODE=live` e
   `EXCHANGE_DEMO=true`). La simulazione viene archiviata e si riparte da zero.
3. Deposita i 100-200 € con un bonifico SEPA.
4. Crea una **chiave API** con permessi **Lettura + Trading**. ❌ **Mai "Prelievo"**: il bot rifiuta di
   partire se la chiave lo permette. Limita la chiave all'**IP del tuo server**.
5. Sul server scrivi le chiavi in `~/cryptobot/.env` e imposta `BOT_MODE=live`, `EXCHANGE_HOSTNAME=eea.okx.com`
   e la valuta `quote: EUR` (o `USDC`) in `config.yaml`. In Europa l'USDT non è più disponibile.
6. Abilita i soldi veri dal server: `cd ~/cryptobot && .venv/bin/python -m cryptobot live`. Il bot controlla
   che la prova sia superata (altrimenti si rifiuta) e chiede di scrivere `HO CAPITO I RISCHI`. Poi riavvialo
   con `sudo systemctl restart cryptobot`. Il punto di partenza è il saldo reale, non quello simulato.

**Tasse (Italia):** dal 2026 le plusvalenze sulle cripto sono tassate al 33%, senza franchigia, e vanno
dichiarate (quadri RT e RW). Con `/esporta` hai il file di tutte le operazioni per il commercialista.
Le regole cambiano: verifica sempre con un professionista.
