# Come è stata scelta la strategia (rapporto onesto)

Data dello studio: 19 dicembre 2026. Dati: candele da 1 minuto di Binance (archivio pubblico),
gennaio 2021 → 18 dicembre 2026, per 20 criptovalute. Nell'elenco ci sono anche monete crollate o sparite:
LUNA (azzerata nel 2022), FTT (FTX fallita), MATIC (rinominata). Così il test non considera solo le monete
"sopravvissute".

## 1. Cosa NON funziona (ed è stato scartato)

180 varianti per velocità (5 famiglie di strategie), 10 monete, 2021-2026, dopo le commissioni:

| Velocità | Varianti in perdita | Risultato mediano all'anno | Migliore (Sharpe) |
|---|---|---|---|
| Candele da 15 minuti | **97%** | **-27%** | 0,24 |
| Candele da 1 ora | 77% | -6% | 0,55 |
| Candele da 4 ore | 28% | 0% | 0,83 |

Le strategie "compra quando crolla" (RSI, Bollinger) sono circa a zero o negative a tutte le velocità.

**Conclusione:** con le commissioni reali (circa 0,1% per operazione) il trading ultraveloce non è profittevole
per un piccolo investitore. Il bot quindi opera su candele da 4 ore: controlla il mercato in continuazione,
ma cambia posizione solo quando c'è un motivo valido.

## 2. Cosa funziona

Seguire i trend su candele da 4 ore funziona dopo i costi su 9-10 monete su 10. La strategia migliore
è la **rotazione momentum**: si tengono le 2-3 cripto più forti tra le 10 più scambiate, e solo se Bitcoin
è in tendenza positiva.

### Validazione walk-forward (il test più onesto)
Il bot sceglie i parametri usando solo il passato e viene giudicato sui 6 mesi successivi, che non ha mai
visto. Il procedimento si ripete scorrendo dal 2022 al 2026.

| Periodo mai visto: lug 2022 → dic 2026 | Rendimento totale | All'anno | Calo massimo |
|---|---|---|---|
| Trend-following classico (3 famiglie) | +87% | +15% | -25% |
| Rotazione momentum (10 monete) | +405% | +44% | -52% |
| Rotazione su universo allargato con monete fallite | +426% | +45% | -46% |
| Comprare e tenere Bitcoin | +129% | +20% | -65% |
| Comprare e tenere 10 cripto | +58% | +11% | -75% |

### Verifiche di robustezza
- **Parametri:** su 108 combinazioni diverse il 100% è positivo e il 90% ha un buon rapporto
  rendimento/rischio (Sharpe > 0,5). Non è un colpo di fortuna su una singola impostazione.
- **Commissioni più alte** (+50%, slippage triplo): resta positiva.
- **Filtro di mercato:** la media mobile di Bitcoin a 50 e 100 giorni funziona, quelle a 20 e a 200 giorni
  funzionano peggio. Per questo il bot usa la media di 50 e 100 invece di sceglierne una sola.
- **Fortuna dell'orario:** decidere sempre alla stessa ora dava risultati tra +20% e +32% all'anno a seconda
  dell'ora scelta. Per eliminare questa fortuna il capitale è diviso in 6 fette, ribilanciate a turno ogni
  4 ore.

## 3. Risultato finale con il motore vero del bot (replay)

Il replay rigioca la storia operazione per operazione, con commissioni 0,10%, slippage 0,05%, arrotondamenti
e ordini minimi. Partenza con 100 $ a luglio 2022, arrivo a dicembre 2026:

| Livello di rischio | Valore finale | All'anno | Calo massimo | Mese peggiore |
|---|---|---|---|---|
| 🛡️ Prudente | 238 $ | +21% | -33% | -13% |
| ⚖️ Equilibrato (predefinito) | 281 $ | +26% | -40% | -14% |
| 🚀 Aggressivo | 322 $ | +30% | -45% | -18% |
| Equilibrato con costi alti | 230 $ | +21% | -42% | -15% |

Anno per anno (Equilibrato, stesso replay): 2022 da luglio -21% (Bitcoin -14%), 2023 +101% (+153%),
2024 +25% (+124%), 2025 +12% (-7%), 2026 +27% (-48%). Negli anni di forte rialzo Bitcoin ha reso di più:
il bot guadagna terreno quando il mercato scende.

### Operazione per operazione (Equilibrato, stesso replay)
701 operazioni complete (dal primo acquisto all'uscita), circa 157 all'anno, durata media 7 giorni. Importi
per ogni 100 $ di conto:

- in guadagno il 33%, con una vincita media di 1,54 $; in perdita il 67%, con una perdita media di 0,45 $;
- la migliore +44,8 $ (SOL, 2023), la peggiore -9,9 $; oltre i 10 $ di guadagno solo 9 operazioni;
- **quasi tutto il profitto viene da 5 operazioni:** senza quelle, da 100 $ si arriverebbe a circa 106 $.
  È il limite più importante: se in futuro non capitano, il bot non guadagna.

## 4. Limiti, detti chiaramente

- **Il passato non garantisce il futuro.** Questi numeri sono la stima più onesta possibile, non una promessa.
- **Ci saranno periodi negativi.** Circa 6 mesi su 10 sono stati in perdita o fermi: il momentum guadagna
  poche volte ma molto (SOL nel 2023, DOGE nel 2024, NEAR nel 2026). Serve pazienza.
- **I cali possono arrivare al -40%** con il livello Equilibrato. Con 100 € vuol dire vederli scendere fino a 60 €
  prima di un eventuale recupero.
- **L'elenco di 20 monete è stato scelto nel 2026.** Ha comunque un piccolo vantaggio di "senno di poi",
  ridotto ma non eliminato dall'inclusione delle monete fallite.
- **I dati dei test vengono da Binance, il bot opera su OKX.** I prezzi sono quasi identici, ma i volumi
  differiscono un po'.

## 5. Come si aggiorna il bot da solo

- Ogni 4 ore ricalcola quali sono le 10 cripto più scambiate: nuove monete entrano, quelle morenti escono.
- Il freno di volatilità si adatta all'agitazione del mercato.
- Ogni mese fa un controllo di salute: confronta i risultati reali con quelli attesi e ti avvisa se qualcosa
  devia.
- Per i miglioramenti futuri (nuove strategie, nuovi test) si lavora insieme: ogni modifica passa dagli stessi
  test prima di andare sul bot.

Per rifare i test: `pip install -r requirements-research.txt`, poi `python -m cryptobot.history ...`
e gli script in `research/`.
