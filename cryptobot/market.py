"""Dati di mercato.

* `ExchangeMarket`: dati in tempo reale dall'exchange (OKX) tramite la libreria ccxt.
* `HistoricalMarket`: gli stessi dati presi dall'archivio storico, per rigiocare il passato
  con il motore vero del bot (research/replay.py).
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass

import numpy as np
import pandas as pd

log = logging.getLogger("cryptobot.market")

BAR = pd.Timedelta(hours=4)
BAR_MS = 4 * 3600 * 1000


@dataclass
class Quote:
    bid: float
    ask: float
    last: float

    @property
    def mid(self) -> float:
        if self.bid and self.ask:
            return (self.bid + self.ask) / 2
        return self.last


def last_closed_bar(now: pd.Timestamp, delay_s: int = 20) -> pd.Timestamp:
    """Orario di apertura dell'ultima candela da 4 ore già chiusa (con un piccolo margine)."""
    t = (now - pd.Timedelta(seconds=delay_s)).floor("4h")
    return t - BAR


def _retry(fn, *args, tries=4, **kw):
    err = None
    for i in range(tries):
        try:
            return fn(*args, **kw)
        except Exception as e:  # errori di rete temporanei
            err = e
            log.warning("tentativo %s fallito: %s", i + 1, e)
            time.sleep(1.5 * (i + 1))
    raise err


class ExchangeMarket:
    def __init__(self, cfg):
        import ccxt
        self.cfg = cfg
        klass = getattr(ccxt, cfg.exchange)
        opts = {"enableRateLimit": True, "requests_trust_env": True, "timeout": 20000}
        if cfg.exchange_hostname:
            opts["hostname"] = cfg.exchange_hostname
        self.ex = klass(opts)
        self._candles: dict[str, pd.DataFrame] = {}
        self._failed: set[str] = set()      # cripto non scaricate nell'ultimo aggiornamento (errore di rete)
        self.markets = None
        self.symbols: dict[str, str] = {}   # base -> simbolo exchange, es. BTC -> BTC/USDT

    def connect(self):
        self.markets = _retry(self.ex.load_markets)
        q = self.cfg.quote
        self.symbols = {b: f"{b}/{q}" for b in self.cfg.pool
                        if f"{b}/{q}" in self.markets and self.markets[f"{b}/{q}"].get("active", True)}
        if "BTC" not in self.symbols:
            raise RuntimeError(f"BTC/{q} non disponibile su {self.cfg.exchange}")
        log.info("mercati caricati: %d cripto disponibili", len(self.symbols))
        return self

    # ---------------------------------------------------------------- candele
    def _fetch_since(self, symbol: str, since_ms: int, until_ms: int) -> list:
        out = []
        cursor = since_ms
        while cursor < until_ms:
            batch = _retry(self.ex.fetch_ohlcv, symbol, "4h", since=cursor, limit=300)
            if not batch:
                break
            out += batch
            nxt = batch[-1][0] + BAR_MS
            if nxt <= cursor:
                break
            cursor = nxt
            if len(batch) < 2:
                break
        return out

    def update(self, now: pd.Timestamp | None = None) -> pd.Timestamp:
        """Aggiorna le candele di tutte le cripto fino all'ultima chiusa. Ritorna quell'orario."""
        now = now or pd.Timestamp.now(tz="UTC")
        last = last_closed_bar(now)
        until_ms = int((last + BAR).timestamp() * 1000)
        start_ms = int((last - pd.Timedelta(days=self.cfg.history_days)).timestamp() * 1000)
        self._failed = set()
        for base, sym in self.symbols.items():
            df = self._candles.get(base)
            since = start_ms if df is None or df.empty else int(df.index[-1].timestamp() * 1000)
            try:
                rows = self._fetch_since(sym, since, until_ms)
            except Exception as e:
                log.warning("candele %s non aggiornate: %s", sym, e)
                self._failed.add(base)
                continue
            if rows:
                new = pd.DataFrame(rows, columns=["t", "open", "high", "low", "close", "volume"])
                new.index = pd.to_datetime(new.pop("t"), unit="ms", utc=True)
                df = new if df is None else pd.concat([df, new])
                df = df[~df.index.duplicated(keep="last")].sort_index()
            if df is not None:
                df = df[df.index <= last]  # solo candele chiuse
                df = df[df.index >= last - pd.Timedelta(days=self.cfg.history_days)]
                self._candles[base] = df
        return last

    def missing(self, bar: pd.Timestamp) -> set:
        """Cripto senza la candela `bar` per un problema temporaneo (rete, o exchange in ritardo).

        Una cripto ferma da oltre 2 giorni non è "in ritardo": è stata tolta dal mercato.
        """
        out = set(self._failed)
        for b, d in self._candles.items():
            if len(d) and bar - pd.Timedelta(days=2) <= d.index[-1] < bar:
                out.add(b)
        return out

    def last_close(self, base: str) -> float | None:
        d = self._candles.get(base)
        return float(d["close"].iloc[-1]) if d is not None and len(d) else None

    def matrices(self):
        """closes, dvol (4h) e chiusure giornaliere di BTC, nel formato atteso dalla strategia."""
        closes = pd.DataFrame({b: d["close"] for b, d in self._candles.items() if len(d)})
        dvol = pd.DataFrame({b: d["close"] * d["volume"] for b, d in self._candles.items() if len(d)})
        full = pd.date_range(closes.index.min(), closes.index.max(), freq="4h", tz="UTC")
        closes, dvol = closes.reindex(full), dvol.reindex(full)
        btc = self._candles["BTC"]["close"].resample("1D").last().dropna()
        return closes, dvol, btc

    def latest_bar(self) -> pd.Timestamp | None:
        d = self._candles.get("BTC")
        return d.index[-1] if d is not None and len(d) else None

    # ---------------------------------------------------------------- prezzi
    def quotes(self, bases: list[str] | None = None) -> dict[str, Quote]:
        bases = bases or list(self.symbols)
        syms = [self.symbols[b] for b in bases if b in self.symbols]
        tk = _retry(self.ex.fetch_tickers, syms)
        out = {}
        for b in bases:
            t = tk.get(self.symbols.get(b, ""))
            if t and t.get("last"):
                out[b] = Quote(t.get("bid") or t["last"], t.get("ask") or t["last"], t["last"])
        return out

    def eur_per_quote(self) -> float | None:
        """Quanti euro vale 1 unità della valuta di conto (es. 1 USDT ~ 0,95 EUR)."""
        q = self.cfg.quote
        if q == "EUR":
            return 1.0
        for sym, inv in ((f"{q}/EUR", False), (f"EUR/{q}", True)):
            if self.markets and sym in self.markets:
                try:
                    last = _retry(self.ex.fetch_ticker, sym)["last"]
                    return 1 / last if inv else last
                except Exception:
                    return None
        return None

    def amount_step(self, base: str) -> tuple[float, float]:
        """(passo minimo della quantità, quantità minima) per l'ordine."""
        m = self.markets[self.symbols[base]]
        step = m.get("precision", {}).get("amount") or 1e-8
        mn = (m.get("limits", {}).get("amount") or {}).get("min") or 0.0
        return float(step), float(mn)


class HistoricalMarket:
    """Rigioca la storia: espone gli stessi metodi di ExchangeMarket ma su dati d'archivio."""

    def __init__(self, closes: pd.DataFrame, dvol: pd.DataFrame, opens: pd.DataFrame, btc_daily: pd.Series,
                 eur: float | None = 0.92):
        self.closes, self.dvol, self.opens, self.btc = closes, dvol, opens, btc_daily
        self.symbols = {b: b for b in closes.columns}
        self.now_bar: pd.Timestamp | None = None
        self._eur = eur

    def connect(self):
        return self

    def set_time(self, bar_open: pd.Timestamp):
        self.now_bar = bar_open

    def update(self, now=None):
        return self.now_bar

    def matrices(self):
        t = self.now_bar
        return self.closes.loc[:t], self.dvol.loc[:t], self.btc.loc[:t.floor("1D") - pd.Timedelta(days=0)]

    def latest_bar(self):
        return self.now_bar

    def missing(self, bar):
        return set()

    def last_close(self, base):
        s = self.closes[base].loc[:self.now_bar].dropna() if base in self.closes else []
        return float(s.iloc[-1]) if len(s) else None

    def quotes(self, bases=None):
        """Prezzo di esecuzione = apertura della candela successiva a quella appena chiusa."""
        nxt = self.now_bar + BAR
        row = self.opens.loc[nxt] if nxt in self.opens.index else self.closes.loc[self.now_bar]
        out = {}
        for b in bases or self.symbols:
            v = row.get(b, np.nan)
            if pd.notna(v):
                out[b] = Quote(v * 0.9998, v * 1.0002, v)
        return out

    def eur_per_quote(self):
        return self._eur

    def amount_step(self, base):
        return 1e-8, 0.0
