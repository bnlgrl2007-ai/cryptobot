"""Il cervello operativo del bot.

A ogni "battito" (ogni 30 secondi circa):
  1. quando si chiude una nuova candela da 4 ore scarica i dati e chiede alla strategia cosa fare;
  2. confronta il portafoglio attuale con quello desiderato e invia gli ordini necessari;
  3. aggiorna il valore del portafoglio e controlla i limiti di rischio;
  4. prepara i messaggi (operazioni, report, allarmi) che il bot Telegram poi invia.

Il motore è lo stesso in simulazione, con soldi veri e nei test sul passato (replay).
"""
from __future__ import annotations

import logging
import threading
import traceback

import pandas as pd

from . import explain
from .broker import Order
from .market import BAR, Quote
from .strategy import StrategyParams, decide

log = logging.getLogger("cryptobot.engine")

DD_WARNINGS = (0.10, 0.20, 0.30)
BRAKE = {"prudente": 0.35, "equilibrato": 0.45, "aggressivo": 0.55}
DATA_GRACE = pd.Timedelta(minutes=20)   # quanto aspettare i dati mancanti prima di decidere comunque
READY_MIN_DAYS = 42
READY_MIN_TRADES = 10


class LiveSource:
    """Decisioni calcolate al momento sugli ultimi dati scaricati."""

    def __init__(self, market):
        self.market = market

    def decide(self, bar: pd.Timestamp, params: StrategyParams):
        closes, dvol, btc = self.market.matrices()
        return decide(closes, dvol, btc, params, at=bar)


class Engine:
    def __init__(self, cfg, store, market, broker, source=None, notify: bool = True):
        self.cfg, self.store, self.market, self.broker = cfg, store, market, broker
        self.source = source or LiveSource(market)
        self.notify_enabled = notify
        self._eur_cache = (None, None)
        self._fail_count = 0
        # un solo "giro" alla volta: il ciclo automatico e i comandi da Telegram (pausa, stop)
        # non possono mai modificare portafoglio e stato nello stesso istante
        self._lock = threading.RLock()
        st = self.state()
        if "start_time" not in st:
            st.update(start_time=None, initial_capital=cfg.initial_capital, last_bar=None, peak_equity=None,
                      paused=False, stopped=False, stop_reason="", dd_alerts=[], last_snapshot=None,
                      last_report=None, last_weekly=None, last_monthly=None, last_error_alert=None,
                      ready_notified=False, regime=None, day_equity=None, day=None, big_loss_alert_day=None)
            self.save_state(st)

    # ---------------------------------------------------------------- stato e impostazioni
    def state(self) -> dict:
        return self.store.get("state", {})

    def save_state(self, st: dict):
        self.store.set("state", st)

    def settings(self) -> dict:
        s = self.store.get("settings", {})
        return {k: s.get(k, getattr(self.cfg, k)) for k in
                ("risk_level", "notify_mode", "quiet_enabled", "quiet_start", "quiet_end", "report_time", "show_eur")}

    def update_setting(self, key, value):
        s = self.store.get("settings", {})
        s[key] = value
        self.store.set("settings", s)

    def params(self) -> StrategyParams:
        return StrategyParams(risk_level=self.settings()["risk_level"])

    def send(self, category: str, text: str, photo: str | None = None):
        """category: trade | detail | report | alert"""
        if self.notify_enabled:
            self.store.queue(category, text, photo)

    # ---------------------------------------------------------------- valori
    def eur_rate(self, now=None) -> float | None:
        t, v = self._eur_cache
        now = now or pd.Timestamp.now(tz="UTC")
        if t is None or now - t > pd.Timedelta(hours=1):
            try:
                v = self.market.eur_per_quote()
            except Exception:
                v = None
            self._eur_cache = (now, v)
        return v

    def valuation(self, quotes=None) -> dict:
        cash, pos = self.broker.balances()
        if quotes is None:
            quotes = self.market.quotes(list(pos) + ["BTC"]) if pos else self.market.quotes(["BTC"])
        for b in pos:
            # senza un prezzo la posizione varrebbe zero e farebbe scattare il freno: si usa l'ultimo noto
            if b not in quotes:
                last = self.market.last_close(b)
                if last is None:
                    raise RuntimeError(f"prezzo di {b} non disponibile")
                quotes[b] = Quote(last, last, last)
        values = {b: q * quotes[b].bid for b, q in pos.items() if b in quotes}
        invested = sum(values.values())
        return {"cash": cash, "positions": pos, "values": values, "invested": invested,
                "equity": cash + invested, "quotes": quotes}

    # ---------------------------------------------------------------- ciclo principale
    def tick(self, now: pd.Timestamp | None = None):
        with self._lock:
            self._tick(now)

    def _tick(self, now: pd.Timestamp | None = None):
        now = now or pd.Timestamp.now(tz="UTC")
        st = self.state()
        try:
            if st.get("start_time") is None:
                if self.broker.mode != "paper":      # con soldi veri il punto di partenza è il saldo reale
                    st["initial_capital"] = self.valuation()["equity"]
                st["start_time"] = now.isoformat()
                self.save_state(st)
                self.send("report", explain.welcome(self.cfg, self.settings(), st["initial_capital"]))
            if st.get("liquidate"):
                fills, left = self._liquidate(now)
                if not left:
                    self.send("alert", explain.liquidation_done(fills))
            last_bar = pd.Timestamp(st["last_bar"]) if st.get("last_bar") else None
            expected = (now - pd.Timedelta(seconds=20)).floor("4h") - BAR
            if last_bar is None or expected > last_bar:
                bar = self.market.update(now)
                if bar is not None and (last_bar is None or bar > last_bar):
                    missing = self.market.missing(bar)
                    if missing and now - (bar + BAR) < DATA_GRACE:
                        log.warning("dati in ritardo per %s: riprovo tra poco", ", ".join(sorted(missing)))
                    else:
                        self.on_new_bar(bar, now, missing)
            snap_due = st.get("last_snapshot") is None or now - pd.Timestamp(st["last_snapshot"]) >= pd.Timedelta(minutes=5)
            if snap_due:
                self.snapshot(now)
            self.scheduled(now)
            if self._fail_count >= 3:
                self.store.event("info", "recovered", "Connessione ripristinata")
                self.send("alert", "✅ Connessione ripristinata: il bot ha ripreso a funzionare normalmente.")
            self._fail_count = 0
        except Exception as e:
            self._fail_count += 1
            log.error("errore nel ciclo: %s\n%s", e, traceback.format_exc())
            self.store.event("error", "tick", f"{type(e).__name__}: {e}")
            st = self.state()
            last = st.get("last_error_alert")
            if self._fail_count >= 3 and (last is None or now - pd.Timestamp(last) > pd.Timedelta(hours=2)):
                st["last_error_alert"] = now.isoformat()
                self.save_state(st)
                self.send("alert", explain.error_alert(e))

    # ---------------------------------------------------------------- nuova candela
    def on_new_bar(self, bar: pd.Timestamp, now: pd.Timestamp, missing: set = frozenset()):
        st = self.state()
        p = self.params()
        dec = self.source.decide(bar, p)
        val = self.valuation(self.market.quotes(sorted(set(dec.universe) | set(self.broker.balances()[1]) | {"BTC"})))
        summary = explain.decision_summary(dec, p)
        self.store.save_decision(bar, summary)

        regime_now = all(dec.regime.values())
        regime_any = any(dec.regime.values())
        regime_label = "positivo" if regime_now else ("misto" if regime_any else "negativo")
        if st.get("regime") and st["regime"] != regime_label:
            self.send("trade", explain.regime_change(st["regime"], regime_label, dec))
        st["regime"] = regime_label

        if st.get("stopped") or st.get("paused"):
            self.send("detail", explain.paused_bar(dec, st))
        else:
            orders = self.plan(dec, val, missing)
            if orders:
                fills = self.broker.execute(orders, val["quotes"])
                for f in fills:
                    self.store.add_trade(bar + BAR, f.base, f.side, f.qty, f.price, f.value, f.fee,
                                         reason=explain.trade_reason(f, dec), mode=self.broker.mode,
                                         order_id=f.order_id)
                if fills:
                    after = self.valuation(val["quotes"])
                    self.send("trade", explain.trades_message(fills, dec, after, self.cfg, self.eur_rate(now)))
            self.send("detail", explain.market_update(dec, val, self.cfg, bool(orders)))
        st["last_bar"] = bar.isoformat()
        self.save_state(st)

    def plan(self, dec, val, missing: set = frozenset()) -> list[Order]:
        """Ordini per arrivare ai pesi desiderati. Le cripto con dati mancanti non si toccano."""
        eq = val["equity"]
        if eq <= 0:
            return []
        band = max(self.cfg.min_order, self.cfg.rebalance_band * eq)
        orders = []
        targets = dec.weights
        for b in sorted(set(targets) | set(val["positions"])):
            if b not in val["quotes"] or b in missing:
                continue
            price = val["quotes"][b].mid
            cur_qty = val["positions"].get(b, 0.0)
            cur = cur_qty * price
            tgt = targets.get(b, 0.0) * eq
            diff = tgt - cur
            if tgt < self.cfg.min_order and cur > 0:
                if cur >= self.cfg.min_order * 0.5:   # uscita completa
                    orders.append(Order(b, "sell", cur, qty=cur_qty))
                continue
            if abs(diff) < band:
                continue
            if diff > 0:
                orders.append(Order(b, "buy", diff))
            else:
                orders.append(Order(b, "sell", -diff, qty=-diff / price))
        return orders

    # ---------------------------------------------------------------- valore e rischio
    def snapshot(self, now: pd.Timestamp, quotes=None):
        st = self.state()
        val = self.valuation(quotes)
        eq = val["equity"]
        btc = val["quotes"]["BTC"].last if "BTC" in val["quotes"] else None
        self.store.add_equity(now.isoformat(), eq, val["cash"], val["invested"], btc, self.eur_rate(now))
        st["last_snapshot"] = now.isoformat()
        st["peak_equity"] = max(st.get("peak_equity") or eq, eq)
        local_day = str(now.tz_convert(self.cfg.tz).date())
        if st.get("day") != local_day:
            st["day"], st["day_equity"] = local_day, eq
        self.save_state(st)
        self.risk_checks(eq, now)

    def risk_checks(self, eq: float, now: pd.Timestamp):
        st = self.state()
        peak = st.get("peak_equity") or eq
        dd = eq / peak - 1 if peak > 0 else 0.0
        risk = self.settings()["risk_level"]
        sent = set(st.get("dd_alerts", []))
        if dd > -0.05 and sent:
            sent = set()            # recuperato: gli avvisi si riattivano
        for th in DD_WARNINGS:
            if dd <= -th and th not in sent:
                sent.add(th)
                self.send("alert", explain.drawdown_alert(dd, th, BRAKE[risk], eq, peak, self.cfg, self.eur_rate(now)))
        st["dd_alerts"] = sorted(sent)
        if dd <= -BRAKE[risk] and not st.get("stopped"):
            self.save_state(st)
            self.emergency_stop(f"freno di emergenza: calo del {dd:.0%} dal massimo", now)
            st = self.state()
        # calo forte in un giorno
        day_eq = st.get("day_equity")
        if day_eq and eq / day_eq - 1 <= -0.08 and st.get("big_loss_alert_day") != st.get("day"):
            st["big_loss_alert_day"] = st.get("day")
            self.send("alert", explain.big_daily_loss(eq / day_eq - 1))
        self.save_state(st)

    def emergency_stop(self, reason: str, now: pd.Timestamp | None = None, sell_all: bool = True):
        with self._lock:
            return self._emergency_stop(reason, now, sell_all)

    def _emergency_stop(self, reason: str, now: pd.Timestamp | None = None, sell_all: bool = True):
        # prima ci si ferma, poi si vende: anche se la rete manca il bot non apre più nulla
        st = self.state()
        st["stopped"], st["paused"], st["stop_reason"], st["liquidate"] = True, True, reason, sell_all
        self.save_state(st)
        self.store.event("warning", "stop", reason)
        fills, left = self._liquidate(now) if sell_all else ([], [])
        self.send("alert", explain.emergency_message(reason, fills, left))
        return fills

    def _liquidate(self, now: pd.Timestamp | None = None) -> tuple[list, list]:
        """Vende tutto. Ritorna (vendite fatte, cripto ancora da vendere): il ciclo riprova finché resta qualcosa."""
        fills, left = [], []
        try:
            pos = self.broker.balances()[1]
            left = sorted(pos)
            if pos:
                quotes = self.market.quotes(list(pos))
                fills = self.broker.execute([Order(b, "sell", 0.0, qty=q) for b, q in pos.items()], quotes)
                for f in fills:
                    self.store.add_trade(now or pd.Timestamp.now(tz="UTC"), f.base, f.side, f.qty, f.price, f.value,
                                         f.fee, reason="vendita di emergenza", mode=self.broker.mode,
                                         order_id=f.order_id)
                left = sorted(b for b, q in self.broker.balances()[1].items()
                              if b not in quotes or q * quotes[b].last >= self.cfg.min_order * 0.5)
        except Exception as e:
            log.error("vendita di emergenza non completata, riprovo: %s", e)
            left = left or ["posizioni da verificare"]
        st = self.state()
        st["liquidate"] = bool(left)
        self.save_state(st)
        return fills, left

    def pause(self, on: bool):
        with self._lock:
            self._pause(on)

    def _pause(self, on: bool):
        st = self.state()
        st["paused"] = on
        if not on:
            st["stopped"], st["stop_reason"], st["liquidate"] = False, "", False
            st["peak_equity"] = None           # si riparte: nuovo punto di riferimento
            st["dd_alerts"] = []
        self.save_state(st)
        self.store.event("info", "pause", "pausa" if on else "ripresa")

    # ---------------------------------------------------------------- appuntamenti
    def scheduled(self, now: pd.Timestamp):
        st = self.state()
        s = self.settings()
        local = now.tz_convert(self.cfg.tz)
        hh, mm = map(int, s["report_time"].split(":"))
        today = str(local.date())
        if (local.hour, local.minute) >= (hh, mm) and st.get("last_report") != today:
            st["last_report"] = today
            self.save_state(st)
            self.send("report", explain.daily_report(self, now))
            if local.weekday() == 6 and st.get("last_weekly") != today:
                st = self.state(); st["last_weekly"] = today; self.save_state(st)
                self.send("report", explain.weekly_report(self, now), photo="chart:equity:30")
            month = local.strftime("%Y-%m")
            if local.day == 1 and st.get("last_monthly") != month:
                st = self.state(); st["last_monthly"] = month; self.save_state(st)
                self.send("report", explain.health_check(self, now))
            rd = self.readiness(now)
            st = self.state()
            if rd["ready"] and not st.get("ready_notified") and self.broker.mode == "paper":
                st["ready_notified"] = True
                self.save_state(st)
                self.store.set("ready_passed", now.isoformat())     # resta anche dopo il cambio di modalità
                self.send("alert", explain.ready_message(rd))

    # ---------------------------------------------------------------- statistiche
    def stats(self, now: pd.Timestamp | None = None) -> dict:
        st = self.state()
        rows = self.store.equity_rows()
        init = st.get("initial_capital") or self.cfg.initial_capital
        if not rows:
            return {"equity": init, "initial": init, "ret": 0.0, "max_dd": 0.0, "days": 0.0, "btc_ret": None}
        eq = pd.Series([r["equity"] for r in rows], index=pd.to_datetime([r["time"] for r in rows]))
        btc = pd.Series([r["btc"] for r in rows], index=eq.index).dropna()
        start = pd.Timestamp(st["start_time"]) if st.get("start_time") else eq.index[0]
        days = ((now or eq.index[-1]) - start).total_seconds() / 86400
        dd = float((eq / eq.cummax() - 1).min())
        return {"equity": float(eq.iloc[-1]), "initial": init, "ret": float(eq.iloc[-1] / init - 1),
                "max_dd": dd, "days": days,
                "btc_ret": float(btc.iloc[-1] / btc.iloc[0] - 1) if len(btc) > 1 else None,
                "series": eq, "btc": btc}

    def readiness(self, now: pd.Timestamp | None = None) -> dict:
        s = self.stats(now)
        risk = self.settings()["risk_level"]
        errors = self.store.events(limit=100, level="error",
                                   since=((now or pd.Timestamp.now(tz="UTC")) - pd.Timedelta(days=7)).isoformat())
        trades = self.store.trade_count(self.broker.mode)
        checks = [
            ("Almeno 6 settimane di prova dal vivo", s["days"] >= READY_MIN_DAYS,
             f"{s['days']:.0f} giorni su {READY_MIN_DAYS}"),
            ("In guadagno dopo le commissioni", s["ret"] > 0, explain.pct(s["ret"], d=2)),
            ("Perdita massima entro i limiti", s["max_dd"] > -BRAKE[risk] * 0.7,
             f"{explain.pct(s['max_dd'])} (limite {explain.pct(-BRAKE[risk] * 0.7, d=0)})"),
            ("Abbastanza operazioni per giudicare", trades >= READY_MIN_TRADES, f"{trades} su {READY_MIN_TRADES}"),
            ("Nessun errore tecnico nell'ultima settimana", len(errors) == 0, f"{len(errors)} errori"),
        ]
        return {"ready": all(c[1] for c in checks), "checks": checks, "stats": s}
