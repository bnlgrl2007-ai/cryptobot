# Progetto: bot di trading cripto con Telegram

> Stato al 22/12/2026: strategia validata (vedi RICERCA.md), bot completo, 37 test superati. Revisione del 22/12: corretti i casi rari (rete assente, prezzi mancanti, passaggio ai soldi veri). Manca la messa online (vedi GUIDA.md).

## Requisiti (dalle tue risposte)

| Tema | Scelta |
|---|---|
| Obiettivo | Trading veloce. I test hanno mostrato che sotto le 4 ore le commissioni mangiano i profitti: il bot analizza ogni 4 ore e opera solo quando conviene |
| Mercato | Criptovalute spot, senza leva (BTC, ETH e poche altre molto liquide) |
| Capitale | Prima simulazione; poi 100-200 €, profitti reinvestiti (interesse composto), nessun versamento extra |
| Automazione | Solo simulazione finché il bot non dimostra di funzionare |
| Passaggio ai soldi veri | Almeno 4-6 settimane di simulazione live, in profitto dopo i costi, dentro i limiti di rischio. È il bot a dire quando è pronto |
| Rischio | Calibrato dai test: 3 livelli (Prudente, Equilibrato, Aggressivo) con freno di volatilità. Avvisi a -10%, -20% e -30%; freno di emergenza a -45% (Equilibrato), oltre il peggior calo visto nei test |
| Server | Oracle Cloud Always Free (gratis, sempre acceso, data center a Milano) |
| Interfaccia | Bot Telegram completo: menu a pulsanti, grafici, report, comandi, STOP di emergenza |
| Notifiche | Modalità "normale" (operazioni con spiegazione + riepilogo serale) e "dettagliata" (tutto in tempo reale), si cambia da Telegram |
| Silenzio | Solo di notte (23:00-7:00); gli allarmi di sicurezza arrivano sempre |
| Apprendimento | Ogni operazione spiegata in modo semplice, più una guida per principianti |

## Piano di lavoro

1. **Dati e exchange**: scaricare lo storico a 1-15 minuti di più cripto; scegliere l'exchange per commissioni, autorizzazione MiCA e API (il codice resta multi-exchange).
2. **Laboratorio strategie**: backtest realistico (commissioni, spread, slippage) e validazione walk-forward su dati mai visti. Si tengono solo le strategie che guadagnano davvero dopo i costi.
3. **Motore del bot**: paper trading in tempo reale, gestione del rischio, stato salvato e ripresa automatica dopo crash o riavvii.
4. **Bot Telegram**: interfaccia completa, protetta (risponde solo a te).
5. **Messa online**: server Oracle Cloud, con una guida passo passo per creare gli account.
6. **Soldi veri** (solo quando i criteri sono soddisfatti): chiavi API senza permesso di prelievo e report fiscale annuale (in Italia le plusvalenze cripto vanno dichiarate).
