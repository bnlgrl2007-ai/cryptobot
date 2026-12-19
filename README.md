# Bot di trading cripto con Telegram

Bot automatico per criptovalute spot (senza leva) che si controlla da Telegram.
**Parte in simulazione** e passa ai soldi veri solo dopo aver dimostrato di funzionare.

- **Strategia:** rotazione momentum. Investe nelle 2-3 cripto più forti tra le 10 più scambiate, solo quando
  Bitcoin è in tendenza positiva. Ha un freno automatico quando il mercato è molto agitato.
  Il perché di ogni scelta è in [RICERCA.md](RICERCA.md).
- **Risultati nei test** (lug 2022 → dic 2026, periodo mai visto, livello Equilibrato): circa +26% all'anno,
  con un calo massimo del -40%. Bitcoin nello stesso periodo: +20% all'anno con -65%.
  *Il passato non garantisce il futuro.*
- **Exchange:** OKX (licenza MiCA), tramite la libreria ccxt.
- **Telegram:** menu a pulsanti, spiegazione di ogni operazione, grafici, report, silenzio notturno,
  pulsante di emergenza. Risponde solo al proprietario.
- **Sicurezza:**
  - limiti di perdita e freno di emergenza;
  - le chiavi API con permesso di prelievo vengono rifiutate;
  - lo stato è salvato su disco e il bot riparte da solo dopo un riavvio.

## Installazione
Segui la [GUIDA.md](GUIDA.md): server gratuito Oracle Cloud, un comando, poi abbinamento con Telegram.

## Comandi
```
python -m cryptobot run       # bot Telegram + motore (uso normale)
python -m cryptobot console   # solo motore, messaggi a schermo
python -m cryptobot check     # verifica configurazione e collegamenti
python -m cryptobot status    # situazione attuale
python -m cryptobot pair      # codice di abbinamento Telegram
```

## Struttura
```
cryptobot/
  strategy.py       la strategia (identica nei test e dal vivo)
  engine.py         motore: decisioni, ordini, rischio, report
  market.py         dati da OKX (dal vivo) e dall'archivio (replay)
  broker.py         esecuzione: simulata (paper) o reale (live)
  store.py          memoria su disco (SQLite)
  telegram_bot.py   interfaccia Telegram
  explain.py        tutti i testi in italiano
  charts.py         grafici
research/           test storici, walk-forward, replay del motore vero
tests/              27 test automatici (pytest)
deploy/             installazione e aggiornamento sul server
```

## Test
```
pip install -r requirements-research.txt
pytest -q
```
