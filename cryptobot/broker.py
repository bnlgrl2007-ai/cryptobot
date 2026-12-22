"""Esecuzione degli ordini.

* `PaperBroker`: simulazione realistica (soldi finti). Compra al prezzo di vendita del mercato
  (ask) e vende a quello di acquisto (bid), più uno scostamento prudenziale e la commissione.
* `LiveBroker`: ordini veri sull'exchange. Si attiva SOLO se la modalità è "live" e il bot ha
  superato i criteri di affidabilità. Le chiavi API devono avere il permesso di trading ma
  MAI quello di prelievo.
"""
from __future__ import annotations

import logging
import math
import time
from dataclasses import dataclass

log = logging.getLogger("cryptobot.broker")


@dataclass
class Order:
    base: str
    side: str          # "buy" | "sell"
    value: float       # controvalore desiderato nella valuta di conto
    qty: float = 0.0   # per le vendite: quantità da vendere


@dataclass
class Fill:
    base: str
    side: str
    qty: float
    price: float
    value: float
    fee: float
    order_id: str | None = None


def _floor_step(x: float, step: float) -> float:
    if step <= 0:
        return x
    return math.floor(x / step + 1e-9) * step


class PaperBroker:
    mode = "paper"

    def __init__(self, store, fee: float, slippage: float, initial_capital: float, market=None):
        self.store, self.fee, self.slip, self.market = store, fee, slippage, market
        if store.get("portfolio") is None:
            store.set("portfolio", {"cash": float(initial_capital), "positions": {}})

    # ---------------------------------------------------------------- stato
    def portfolio(self) -> dict:
        return self.store.get("portfolio")

    def _save(self, p):
        self.store.set("portfolio", p)

    def balances(self):
        p = self.portfolio()
        return p["cash"], {k: v for k, v in p["positions"].items() if v > 0}

    # ---------------------------------------------------------------- esecuzione
    def execute(self, orders: list[Order], quotes: dict) -> list[Fill]:
        p = self.portfolio()
        fills = []
        for o in sorted(orders, key=lambda x: x.side != "sell"):   # prima le vendite
            q = quotes.get(o.base)
            if q is None:
                log.warning("nessun prezzo per %s, ordine saltato", o.base)
                continue
            step, mn = self.market.amount_step(o.base) if self.market else (1e-8, 0.0)
            held = p["positions"].get(o.base, 0.0)
            if o.side == "sell":
                price = q.bid * (1 - self.slip)
                qty = min(o.qty if o.qty else o.value / price, held)
                if qty >= held * 0.999:  # vendita totale: niente "polvere" residua
                    qty = held
                else:
                    qty = _floor_step(qty, step)
                if qty <= 0 or qty < mn:
                    continue
                gross = qty * price
                fee = gross * self.fee
                p["cash"] += gross - fee
                p["positions"][o.base] = held - qty
                if p["positions"][o.base] <= 1e-12:
                    p["positions"].pop(o.base)
            else:
                price = q.ask * (1 + self.slip)
                budget = min(o.value, p["cash"])
                qty = _floor_step(budget / (price * (1 + self.fee)), step)
                if qty <= 0 or qty < mn:
                    continue
                gross = qty * price
                fee = gross * self.fee
                p["cash"] -= gross + fee
                p["positions"][o.base] = held + qty
            fills.append(Fill(o.base, o.side, qty, price, gross, fee))
        self._save(p)
        return fills


class LiveBroker:
    """Ordini reali tramite ccxt. Usato solo dopo il periodo di prova e con conferma esplicita."""
    mode = "live"

    def __init__(self, cfg, store, market):
        import ccxt
        if not (cfg.exchange_api_key and cfg.exchange_api_secret):
            raise RuntimeError("Mancano le chiavi API dell'exchange nel file .env")
        klass = getattr(ccxt, cfg.exchange)
        self.ex = klass({"apiKey": cfg.exchange_api_key, "secret": cfg.exchange_api_secret,
                         "password": cfg.exchange_api_password, "enableRateLimit": True,
                         "requests_trust_env": True, "timeout": 20000,
                         **({"hostname": cfg.exchange_hostname} if cfg.exchange_hostname else {})})
        if cfg.exchange_demo:
            self.ex.set_sandbox_mode(True)
        self.ex.load_markets()
        self.cfg, self.store, self.market = cfg, store, market
        self.mode = cfg.mode_name        # "live", oppure "demo" sul conto demo di OKX
        self._check_permissions()

    def _check_permissions(self):
        """Rifiuta di partire se la chiave API permette i prelievi (protezione dei fondi)."""
        try:
            info = self.ex.privateGetAccountConfig()
            perm = str(info.get("data", [{}])[0].get("perm", ""))
            if "withdraw" in perm.lower():
                raise RuntimeError("La chiave API ha il permesso di PRELIEVO: per sicurezza il bot non parte. "
                                   "Crea una chiave con solo 'Lettura' e 'Trading'.")
        except RuntimeError:
            raise
        except Exception as e:  # pragma: no cover - dipende dall'exchange
            log.warning("impossibile verificare i permessi della chiave API: %s", e)

    def balances(self):
        b = self.ex.fetch_balance()
        cash = float(b.get("free", {}).get(self.cfg.quote, 0.0) or 0.0)
        pos = {}
        for base in self.market.symbols:
            amt = float(b.get("total", {}).get(base, 0.0) or 0.0)
            if amt > 0:
                pos[base] = amt
        return cash, pos

    def _wait_fill(self, res: dict, sym: str) -> dict:
        """Gli ordini a mercato si completano in un attimo, ma non sempre subito: aspetta l'esito."""
        oid, det = res.get("id"), res
        for i in range(8):
            try:
                det = self.ex.fetch_order(oid, sym)
                if float(det.get("filled") or 0) > 0 and det.get("status") in (None, "closed", "canceled"):
                    return det
            except Exception as e:
                log.warning("esito dell'ordine %s non ancora disponibile: %s", oid, e)
            time.sleep(0.5)
        if not float(det.get("filled") or 0):
            self.store.event("error", "order", f"Ordine {oid} su {sym} inviato ma esito sconosciuto: "
                                               "controllalo nell'app dell'exchange")
        return det

    def execute(self, orders: list[Order], quotes: dict) -> list[Fill]:
        fills = []
        cash = None
        for o in sorted(orders, key=lambda x: x.side != "sell"):
            sym = self.market.symbols[o.base]
            try:
                if o.side == "buy":
                    # mai più della liquidità rimasta dopo le vendite, le commissioni e gli altri acquisti
                    if cash is None:
                        cash = self.balances()[0]
                    o = Order(o.base, "buy", min(o.value, cash * (1 - self.cfg.fee - 0.001)))
                    if o.value < self.cfg.min_order:
                        continue
                if o.side == "sell":
                    qty = float(self.ex.amount_to_precision(sym, o.qty))
                    if qty <= 0:
                        continue
                    res = self.ex.create_order(sym, "market", "sell", qty)
                else:
                    cost = float(self.ex.cost_to_precision(sym, o.value))
                    if self.ex.has.get("createMarketBuyOrderWithCost"):
                        res = self.ex.create_market_buy_order_with_cost(sym, cost)
                    else:
                        qty = float(self.ex.amount_to_precision(sym, cost / quotes[o.base].ask))
                        res = self.ex.create_order(sym, "market", "buy", qty)
                oid = res.get("id")
                det = self._wait_fill(res, sym) if oid else res
                qty = float(det.get("filled") or 0.0)
                avg = float(det.get("average") or det.get("price") or quotes[o.base].last)
                fee = float((det.get("fee") or {}).get("cost") or qty * avg * self.cfg.fee)
                if o.side == "buy" and (det.get("fee") or {}).get("currency") == o.base:
                    fee = fee * avg    # commissione pagata nella cripto comprata -> convertita
                if qty > 0:
                    fills.append(Fill(o.base, o.side, qty, avg, qty * avg, abs(fee), oid))
                if o.side == "buy":
                    cash -= max(o.value, qty * avg) * (1 + self.cfg.fee)
            except Exception as e:
                log.error("ordine %s %s fallito: %s", o.side, o.base, e)
                self.store.event("error", "order", f"Ordine {o.side} {o.base} fallito: {e}")
        return fills
