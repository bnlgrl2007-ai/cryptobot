"""Tutti i testi del bot, in italiano semplice. Ogni operazione è spiegata: il bot deve insegnare.

I messaggi usano la formattazione HTML di Telegram (<b>grassetto</b>, <i>corsivo</i>, <code>).
"""
from __future__ import annotations

import html
import math

import pandas as pd


RISK_TEXT = {
    "prudente": ("🛡️", "Prudente", "investe meno quando il mercato è agitato. Guadagni più bassi, cadute più leggere."),
    "equilibrato": ("⚖️", "Equilibrato", "il compromesso consigliato tra crescita e sicurezza."),
    "aggressivo": ("🚀", "Aggressivo", "investe di più anche quando il mercato è agitato. Può guadagnare di più ma anche perdere di più."),
}

# Risultati della validazione storica (fuori campione, lug 2022 - dic 2026), vedi RICERCA.md
EXPECTED = {
    "prudente": {"cagr": 0.235, "dd": -0.34},
    "equilibrato": {"cagr": 0.27, "dd": -0.41},
    "aggressivo": {"cagr": 0.31, "dd": -0.46},
}


def esc(s) -> str:
    return html.escape(str(s), quote=False)


def _it(s: str) -> str:
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def num(x: float) -> str:
    """Prezzo in formato italiano con cifre significative sensate (1.871,19 · 4,308 · 0,17122)."""
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "n.d."
    ax = abs(x)
    if ax >= 1000:
        return _it(f"{x:,.2f}")
    if ax >= 1:
        return _it(f"{x:,.4g}") if ax < 100 else _it(f"{x:,.2f}")
    if ax == 0:
        return "0"
    dec = min(12, -math.floor(math.log10(ax)) + 3)
    return _it(f"{x:.{dec}f}".rstrip("0").rstrip("."))


def money(x: float, cfg=None, eur: float | None = None, show_eur: bool = True) -> str:
    q = cfg.quote if cfg else "USDT"
    s = f"{x:,.2f} {q}".replace(",", "X").replace(".", ",").replace("X", ".")
    if eur and show_eur and q != "EUR":
        e = f"{x * eur:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")
        return f"{e} <i>({s})</i>"
    return s


def pct(x: float, sign=True, d=1) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "n.d."
    s = f"{x * 100:+.{d}f}%" if sign else f"{x * 100:.{d}f}%"
    return s.replace(".", ",")


def bar_chart(frac: float, width: int = 10) -> str:
    frac = max(0.0, min(1.0, frac))
    full = round(frac * width)
    return "▓" * full + "░" * (width - full)


def local_time(ts, cfg) -> str:
    return pd.Timestamp(ts).tz_convert(cfg.tz).strftime("%d/%m %H:%M")


# ------------------------------------------------------------------ decisioni
def decision_summary(dec, p) -> dict:
    lb = list(dec.momentum.columns)
    return {
        "time": str(dec.time), "weights": dec.weights, "raw": dec.raw_weights, "scale": dec.scale,
        "regime": {str(k): v for k, v in dec.regime.items()}, "universe": dec.universe,
        "momentum": {c: {str(k): (None if pd.isna(v) else float(v)) for k, v in dec.momentum.loc[c].items()}
                     for c in dec.momentum.index},
        "lookbacks": [int(x) for x in lb], "vol": dec.realized_vol, "risk": p.risk_level,
        "vol_target": p.vol_target,
    }


def _regime_text(regime: dict) -> str:
    items = sorted(regime.items(), key=lambda kv: int(kv[0]))
    on = [int(k) for k, v in items if v]
    if len(on) == len(items):
        return "🟢 <b>positivo</b>: Bitcoin è sopra le medie di " + " e ".join(f"{k}" for k, _ in items) + " giorni"
    if on:
        return f"🟡 <b>misto</b>: Bitcoin è sopra la media di {on[0]} giorni ma non di tutte"
    return "🔴 <b>negativo</b>: Bitcoin è sotto le sue medie, il bot resta per lo più liquido"


def _brake_text(scale: float, vol: float) -> str:
    if scale >= 0.999 or vol is None or math.isnan(vol) or vol <= 0.01:
        return "🌪️ Freno di volatilità: non serve, il portafoglio è calmo"
    return (f"🌪️ Freno di volatilità <b>attivo</b>: il portafoglio oscilla molto ({pct(vol, sign=False, d=0)} annuo), "
            f"quindi il bot investe solo il {pct(scale, sign=False, d=0)} di quanto vorrebbe")


def _strength_rows(dec, limit=6) -> list[str]:
    rows = []
    mom = dec.momentum
    if mom.empty:
        return rows
    col14 = 14 if 14 in mom.columns else mom.columns[0]
    for i, (coin, r) in enumerate(mom.head(limit).iterrows(), 1):
        v14 = r.get(col14)
        v30 = r.get(30, float("nan"))
        w = dec.weights.get(coin, 0.0)
        mark = "✅" if w > 0 else "▫️"
        rows.append(f"{mark} {i}. <b>{esc(coin)}</b>  14g {pct(v14, d=0)} · 30g {pct(v30, d=0)}"
                    + (f"  → {pct(w, sign=False, d=0)}" if w > 0 else ""))
    return rows


def trade_reason(fill, dec) -> str:
    mom = dec.momentum
    if fill.side == "buy":
        if fill.base in mom.index:
            pos = list(mom.index).index(fill.base) + 1
            return f"tra le più forti (n.{pos}), momentum 14g {pct(mom.loc[fill.base].get(14, float('nan')), d=0)}"
        return "aumento del peso"
    w = dec.weights.get(fill.base, 0.0)
    if w == 0:
        if not any(dec.regime.values()):
            return "mercato negativo: si va in liquidità"
        if fill.base not in mom.index:
            return "uscita dalle 10 più scambiate"
        return "non più tra le più forti"
    return "riduzione del peso (ribilanciamento)"


def trades_message(fills, dec, val, cfg, eur) -> str:
    buys = [f for f in fills if f.side == "buy"]
    sells = [f for f in fills if f.side == "sell"]
    lines = ["🔔 <b>Operazioni eseguite</b>" + (" <i>(simulazione)</i>" if cfg.mode_name != "live" else "")]
    for f in sells:
        lines.append(f"🔴 <b>Venduto {esc(f.base)}</b>: {money(f.value, cfg)} a {num(f.price)}\n"
                     f"     <i>Perché: {esc(trade_reason(f, dec))}</i>")
    for f in buys:
        lines.append(f"🟢 <b>Comprato {esc(f.base)}</b>: {money(f.value, cfg)} a {num(f.price)}\n"
                     f"     <i>Perché: {esc(trade_reason(f, dec))}</i>")
    fee = sum(f.fee for f in fills)
    eq = val["equity"]
    lines.append(f"\n💰 Commissioni: {money(fee, cfg)}")
    lines.append(f"📦 Investito: {pct(val['invested'] / eq if eq else 0, sign=False, d=0)} · "
                 f"Liquidità: {pct(val['cash'] / eq if eq else 0, sign=False, d=0)}")
    lines.append(f"💼 Valore totale: <b>{money(eq, cfg, eur)}</b>")
    return "\n".join(lines)


def market_update(dec, val, cfg, traded: bool) -> str:
    lines = [f"📡 <b>Analisi delle {local_time(dec.time + pd.Timedelta(hours=4), cfg)}</b>",
             f"Mercato: {_regime_text(dec.regime)}"]
    lines.append(_brake_text(dec.scale, dec.realized_vol))
    rows = _strength_rows(dec)
    if rows:
        lines.append("\n🏆 <b>Classifica forza</b> (tra le 10 più scambiate):")
        lines += rows
    tot = sum(dec.weights.values())
    lines.append(f"\n🎯 Obiettivo: investito {pct(tot, sign=False, d=0)}, liquido {pct(1 - tot, sign=False, d=0)}")
    if not traded:
        if tot == 0 and not val["values"]:
            lines.append("✋ Nessuna operazione: nessuna occasione valida, resto in liquidità al sicuro.")
        else:
            lines.append("✋ Nessuna operazione: il portafoglio è già vicino all'obiettivo "
                         "(evito micro-operazioni che costerebbero solo commissioni).")
    return "\n".join(lines)


def paused_bar(dec, st) -> str:
    why = st.get("stop_reason") or "messo in pausa da te"
    return (f"⏸ <b>Bot in pausa</b> ({esc(why)}): analisi fatta, nessuna operazione eseguita.\n"
            f"Mercato: {_regime_text(dec.regime)}\nUsa /riprendi quando vuoi ripartire.")


def regime_change(old, new, dec) -> str:
    icons = {"positivo": "🟢", "misto": "🟡", "negativo": "🔴"}
    txt = {
        "positivo": "Bitcoin è tornato sopra le sue medie: il mercato è in salute, il bot può investire.",
        "misto": "Segnali contrastanti: il bot investe con più cautela.",
        "negativo": "Bitcoin è sceso sotto le sue medie: il bot si mette al riparo in liquidità. "
                    "È così che si evitano i crolli più pesanti.",
    }
    return f"{icons.get(new, '')} <b>Il mercato è cambiato: da {old} a {new}</b>\n{txt.get(new, '')}"


# ------------------------------------------------------------------ allarmi
def drawdown_alert(dd, th, brake, eq, peak, cfg, eur) -> str:
    return (f"⚠️ <b>Attenzione: il portafoglio è sceso del {pct(-dd, sign=False, d=0)} dal suo massimo</b>\n"
            f"Massimo: {money(peak, cfg, eur)}\nOra: {money(eq, cfg, eur)}\n\n"
            "Nei test sul passato cali così sono capitati e poi sono stati recuperati: fa parte del gioco. "
            f"Se il calo arrivasse al {pct(brake, sign=False, d=0)} scatterebbe il <b>freno di emergenza</b> "
            "(vendita di tutto e pausa).\nSe vuoi fermarlo prima, premi 🛑 nel /menu.")


def big_daily_loss(chg) -> str:
    return (f"📉 <b>Giornata difficile: {pct(chg, d=1)} da stamattina</b>\n"
            "Il mercato cripto può muoversi molto in un giorno. Il bot continua a seguire le sue regole; "
            "nessuna azione richiesta.")


def emergency_message(reason, fills, left=()) -> str:
    sold = ", ".join(f"{f.base}" for f in fills) or ("ancora niente" if left else "nessuna posizione aperta")
    text = (f"🛑 <b>STOP: {esc(reason)}</b>\nVenduto: {esc(sold)}.\n"
            "Il bot è in pausa e non farà nuove operazioni finché non scrivi /riprendi.")
    if left:
        text += (f"\n\n⚠️ <b>Non ancora venduto:</b> {esc(', '.join(left))}. L'exchange non ha risposto: "
                 "riprovo da solo ogni 30 secondi e ti avviso appena ho finito.")
    return text


def liquidation_done(fills) -> str:
    sold = ", ".join(f.base for f in fills)
    return "✅ <b>Vendita di emergenza completata.</b>" + (f"\nVenduto: {esc(sold)}." if sold else "")


def error_alert(e) -> str:
    return ("🔧 <b>Problema tecnico</b>\nIl bot non riesce a comunicare con l'exchange da qualche minuto "
            f"(<code>{esc(type(e).__name__)}</code>). Riprova da solo in automatico; "
            "ti avviso quando è tutto a posto. I tuoi fondi non sono in pericolo.")


# ------------------------------------------------------------------ report
def mode_label(cfg) -> str:
    return {"paper": "SIMULAZIONE (soldi finti)", "demo": "CONTO DEMO OKX (soldi finti)"}.get(cfg.mode_name, "SOLDI VERI")


def welcome(cfg, s, capital=None) -> str:
    icon, name, _ = RISK_TEXT[s["risk_level"]]
    return (f"🚀 <b>Bot avviato!</b>\nModalità: <b>{mode_label(cfg)}</b>\n"
            f"Capitale iniziale: {money(cfg.initial_capital if capital is None else capital, cfg)}\nLivello di rischio: {icon} {name}\n\n"
            "Il bot analizza il mercato ogni 4 ore e ribilancia una delle 6 'fette' del capitale. "
            "Ti spiegherò ogni operazione. Scrivi /menu per iniziare.")


def _stats_block(engine, now) -> list[str]:
    s = engine.stats(now)
    cfg = engine.cfg
    eur = engine.eur_rate(now)
    show = engine.settings()["show_eur"]
    lines = [f"💼 Valore: <b>{money(s['equity'], cfg, eur, show)}</b>",
             f"📈 Dall'inizio: <b>{pct(s['ret'])}</b> in {s['days']:.0f} giorni"]
    if s.get("btc_ret") is not None:
        lines.append(f"₿ Bitcoin nello stesso periodo: {pct(s['btc_ret'])}")
    lines.append(f"📉 Calo massimo: {pct(s['max_dd'])}")
    return lines


def daily_report(engine, now) -> str:
    st = engine.state()
    s = engine.stats(now)
    cfg = engine.cfg
    day_eq = st.get("day_equity") or s["equity"]
    since = (now - pd.Timedelta(days=1)).isoformat()
    tr = engine.store.trades(limit=100, since=since, mode=engine.broker.mode)
    val = engine.valuation()
    lines = [f"🌙 <b>Riepilogo del {now.tz_convert(cfg.tz).strftime('%d/%m/%Y')}</b>",
             f"Oggi: <b>{pct(s['equity'] / day_eq - 1 if day_eq else 0)}</b>"]
    lines += _stats_block(engine, now)
    lines.append(f"🔁 Operazioni nelle ultime 24 ore: {len(tr)}")
    if val["values"]:
        lines.append("\n<b>Posizioni:</b>")
        for b, v in sorted(val["values"].items(), key=lambda kv: -kv[1]):
            lines.append(f"• {esc(b)}: {money(v, cfg)} ({pct(v / val['equity'], sign=False, d=0)})")
    else:
        lines.append("\nTutto in liquidità 💵")
    if st.get("paused"):
        lines.append("\n⏸ Il bot è in pausa.")
    lines.append("\n" + lesson_of_the_day(now))
    return "\n".join(lines)


def weekly_report(engine, now) -> str:
    lines = ["📅 <b>Riepilogo settimanale</b>"] + _stats_block(engine, now)
    tr = engine.store.trades(limit=1000, since=(now - pd.Timedelta(days=7)).isoformat(),
                             mode=engine.broker.mode)
    fees = sum(t["fee"] for t in tr)
    lines.append(f"🔁 Operazioni della settimana: {len(tr)} · commissioni {money(fees, engine.cfg)}")
    lines.append("\nIl grafico mostra il tuo portafoglio confrontato con Bitcoin.")
    return "\n".join(lines)


def health_check(engine, now) -> str:
    s = engine.stats(now)
    risk = engine.settings()["risk_level"]
    exp = EXPECTED[risk]
    dd_ok = s["max_dd"] > exp["dd"] * 1.1
    lines = ["🩺 <b>Controllo mensile di salute</b>"] + _stats_block(engine, now)
    lines.append(f"\nAttese dai test storici ({RISK_TEXT[risk][1]}): circa {pct(exp['cagr'], d=0)} all'anno, "
                 f"cali fino a {pct(exp['dd'], d=0)}.")
    lines.append("✅ Il comportamento è coerente con i test." if dd_ok else
                 "⚠️ Il calo massimo è oltre quanto visto nei test: valuta di passare a 'Prudente' o di mettere in pausa.")
    lines.append("<i>Ricorda: un mese è poco per giudicare. Contano i risultati su molti mesi.</i>")
    return "\n".join(lines)


def ready_message(rd) -> str:
    lines = ["🎓 <b>Il bot ha superato il periodo di prova!</b>"]
    lines += [f"✅ {esc(name)}: {esc(detail)}" for name, ok, detail in rd["checks"]]
    lines.append("\nSe vuoi passare ai soldi veri, apri la guida <b>GUIDA.md → Passare ai soldi veri</b>. "
                 "Nessuna fretta: puoi anche continuare in simulazione quanto vuoi.")
    return "\n".join(lines)


def readiness_card(rd) -> str:
    lines = ["🎓 <b>Pronto per i soldi veri?</b>\n"]
    done = sum(1 for c in rd["checks"] if c[1])
    lines.append(f"{bar_chart(done / len(rd['checks']))} {done}/{len(rd['checks'])}\n")
    for name, ok, detail in rd["checks"]:
        lines.append(f"{'✅' if ok else '⏳'} {esc(name)}\n     <i>{esc(detail)}</i>")
    lines.append("\n" + ("🟢 <b>Sì!</b> Tutti i criteri sono soddisfatti." if rd["ready"] else
                         "🟡 <b>Non ancora.</b> Il bot deve prima dimostrare di funzionare. Pazienza: è la tua protezione."))
    return "\n".join(lines)


def status_card(engine, now) -> str:
    st = engine.state()
    s = engine.settings()
    cfg = engine.cfg
    icon, name, _ = RISK_TEXT[s["risk_level"]]
    val = engine.valuation()
    eq = val["equity"]
    lines = [f"📊 <b>Situazione</b> — {now.tz_convert(cfg.tz).strftime('%d/%m %H:%M')}",
             f"Modalità: {'💶 Soldi veri' if cfg.mode_name == 'live' else '🧪 Simulazione'} · Rischio: {icon} {name}",
             f"Stato: {'⏸ In pausa' if st.get('paused') else '▶️ Attivo'}"
             + (f" ({esc(st.get('stop_reason'))})" if st.get("stop_reason") else "")]
    lines += _stats_block(engine, now)
    lines.append(f"📦 Investito {pct(val['invested'] / eq if eq else 0, sign=False, d=0)} {bar_chart(val['invested'] / eq if eq else 0)}")
    last = engine.store.last_decision()
    if last:
        lines.append(f"Mercato: {_regime_text(last['regime'])}")
    nxt = (now.floor("4h") + pd.Timedelta(hours=4))
    lines.append(f"⏭ Prossima analisi: {nxt.tz_convert(cfg.tz).strftime('%H:%M')}")
    return "\n".join(lines)


def portfolio_card(engine) -> str:
    val = engine.valuation()
    cfg = engine.cfg
    eq = val["equity"]
    lines = ["💼 <b>Portafoglio</b>"]
    if not val["values"]:
        lines.append("Nessuna cripto in portafoglio: tutto in liquidità 💵")
    for b, v in sorted(val["values"].items(), key=lambda kv: -kv[1]):
        qty = val["positions"][b]
        lines.append(f"• <b>{esc(b)}</b> {bar_chart(v / eq, 8)} {pct(v / eq, sign=False, d=0)}\n"
                     f"   {num(qty)} × {num(val['quotes'][b].bid)} = {money(v, cfg)}")
    lines.append(f"• <b>Liquidità</b> {bar_chart(val['cash'] / eq, 8)} {pct(val['cash'] / eq, sign=False, d=0)}"
                 f" = {money(val['cash'], cfg)}")
    lines.append(f"\nTotale: <b>{money(eq, cfg, engine.eur_rate(), engine.settings()['show_eur'])}</b>")
    return "\n".join(lines)


def trades_card(engine, n=12) -> str:
    tr = engine.store.trades(limit=n, mode=engine.broker.mode)
    if not tr:
        return "🧾 Nessuna operazione ancora. Il bot opera quando il mercato offre occasioni."
    lines = [f"🧾 <b>Ultime {len(tr)} operazioni</b>"]
    for t in tr:
        icon = "🟢" if t["side"] == "buy" else "🔴"
        verb = "Comprato" if t["side"] == "buy" else "Venduto"
        lines.append(f"{icon} {local_time(t['time'], engine.cfg)} {verb} <b>{esc(t['symbol'])}</b> "
                     f"{money(t['value'], engine.cfg)}\n     <i>{esc(t['reason'] or '')}</i>")
    lines.append(f"\nCommissioni totali pagate: {money(engine.store.fees_total(engine.broker.mode), engine.cfg)}")
    return "\n".join(lines)


def why_card(engine) -> str:
    d = engine.store.last_decision()
    if not d:
        return "🧠 Il bot non ha ancora fatto la prima analisi. Arriverà entro 4 ore."
    lines = ["🧠 <b>Perché il bot ha questo portafoglio?</b>\n",
             f"1️⃣ <b>Il mercato</b>: {_regime_text(d['regime'])}"]
    lines.append("2️⃣ " + _brake_text(d["scale"], d.get("vol") or float("nan")))
    lines.append("3️⃣ <b>Le più forti</b> tra le 10 cripto più scambiate (rendimento recente):")
    mom = sorted(d["momentum"].items(), key=lambda kv: -(kv[1].get("14") or -9))[:6]
    for i, (c, m) in enumerate(mom, 1):
        w = d["weights"].get(c, 0)
        lines.append(f"   {'✅' if w > 0 else '▫️'} {i}. {esc(c)}: 7g {pct(m.get('7'), d=0)} · 14g {pct(m.get('14'), d=0)} · "
                     f"30g {pct(m.get('30'), d=0)} · 60g {pct(m.get('60'), d=0)}")
    lines.append("\nIl bot combina 16 varianti di questa regola (diversi periodi e numero di cripto) "
                 "e fa la media: così una singola scelta sbagliata pesa poco.")
    if d["weights"]:
        lines.append("\n🎯 <b>Pesi obiettivo</b>: " + ", ".join(f"{esc(c)} {pct(w, sign=False, d=0)}"
                                                         for c, w in sorted(d["weights"].items(), key=lambda kv: -kv[1])))
    else:
        lines.append("\n🎯 Obiettivo: <b>tutto in liquidità</b>.")
    return "\n".join(lines)


# ------------------------------------------------------------------ lezioni
LESSONS = {
    "come": ("🤖 Come funziona il bot",
             "Il bot segue una strategia chiamata <b>rotazione momentum</b>:\n"
             "1. guarda le 10 cripto più scambiate del momento;\n"
             "2. sceglie quelle salite di più nelle ultime settimane (chi corre tende a continuare a correre per un po');\n"
             "3. investe solo se Bitcoin, che guida tutto il mercato, è in salute;\n"
             "4. se il mercato è troppo agitato investe una parte minore;\n"
             "5. ogni 4 ore ricontrolla e aggiusta una 'fetta' del capitale.\n\n"
             "Non prevede il futuro: segue i trend e scappa quando il mercato gira."),
    "momentum": ("🏃 Cos'è il momentum",
                 "È la tendenza di ciò che sta salendo a continuare a salire per un po'. È uno degli effetti "
                 "più studiati in finanza, presente in azioni, materie prime e cripto. Il bot misura il "
                 "momentum come rendimento degli ultimi 7, 14, 30 e 60 giorni."),
    "trend": ("📈 Il filtro di mercato",
              "Quando Bitcoin è sotto la sua media mobile (il prezzo medio degli ultimi 50 o 100 giorni) "
              "il mercato è in fase negativa. In quelle fasi il bot resta in liquidità: nel 2022 e nel 2026, "
              "mentre Bitcoin perdeva il 50-65%, il bot ha limitato i danni."),
    "drawdown": ("📉 Cos'è il drawdown",
                 "È il calo dal punto più alto raggiunto. Se il tuo portafoglio arriva a 120 € e poi scende "
                 "a 96 €, il drawdown è del -20%. Ogni strategia ne ha: nei test il bot ha avuto cali "
                 "fino al -40% circa prima di recuperare. Per questo si investono solo soldi che puoi "
                 "permetterti di vedere scendere."),
    "commissioni": ("💸 Le commissioni",
                    "Ogni compravendita costa circa lo 0,1% all'exchange, più una piccola differenza di prezzo. "
                    "Sembra poco, ma chi fa centinaia di operazioni al giorno si fa mangiare tutto. Per questo "
                    "il bot evita le micro-operazioni e i test hanno escluso il trading ultraveloce."),
    "volatilita": ("🌪️ Volatilità e freno",
                   "La volatilità misura quanto il prezzo si muove su e giù. Quando è alta, il bot riduce la "
                   "parte investita per mantenere costante il livello di rischio. È come rallentare in "
                   "macchina quando piove."),
    "simulazione": ("🧪 Perché prima la simulazione",
                    "I test sul passato sono utili ma non bastano. La simulazione dal vivo verifica che tutto "
                    "funzioni con dati veri, prezzi veri e imprevisti veri, senza rischiare un euro. Si passa "
                    "ai soldi veri solo quando il bot lo ha dimostrato (vedi /pronto)."),
    "rischi": ("⚠️ I rischi, detti onestamente",
               "• Nessuna strategia è garantita: il futuro può essere diverso dal passato.\n"
               "• Le cripto possono perdere molto valore molto in fretta.\n"
               "• Un exchange può avere problemi tecnici o legali.\n"
               "• Investi solo soldi che puoi permetterti di perdere.\n"
               "• Diffida di chiunque prometta guadagni sicuri: è il segno di una truffa."),
    "tasse": ("🧾 Tasse in Italia",
              "Dal 2026 le plusvalenze sulle cripto sono tassate al 33% (senza la vecchia franchigia di "
              "2.000 €) e vanno indicate nella dichiarazione dei redditi (quadri RT e RW). Il bot salva "
              "tutte le operazioni: con /esporta ottieni il file da dare al commercialista. "
              "<i>Verifica sempre con un professionista: le regole cambiano.</i>"),
    "rendimenti": ("🎯 Cosa aspettarsi",
                   "Nei test onesti (su anni mai visti dal bot) il livello Equilibrato ha fatto in media circa "
                   "+27% all'anno, ma con anni negativi e cali fino al -41%. Alcuni mesi saranno in perdita: "
                   "è normale. Con 100 € un buon anno può voler dire 20-30 € di guadagno: il bot è uno "
                   "strumento per imparare e far crescere i risparmi con calma, non una macchina per soldi facili."),
}


def lesson_of_the_day(now) -> str:
    keys = list(LESSONS)
    k = keys[now.day_of_year % len(keys)]
    title, _ = LESSONS[k]
    return f"🎓 <i>Lezione del giorno: {title} → /impara</i>"
