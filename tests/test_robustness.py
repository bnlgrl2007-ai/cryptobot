"""Casi rari ma pericolosi: rete che cade, prezzi mancanti, passaggio ai soldi veri."""
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

import cryptobot.__main__ as cli
import cryptobot.broker as broker_mod
import cryptobot.market as market_mod
from cryptobot.broker import LiveBroker, Order, PaperBroker
from cryptobot.engine import Engine
from cryptobot.market import BAR, ExchangeMarket, Quote
from cryptobot.store import Store

NOW = pd.Timestamp("2026-12-20 12:01", tz="UTC")


class FakeExchange:
    """Tre cripto in salita; si può simulare un guasto su una sola di esse."""
    def __init__(self):
        self.broken = None
        self.idx = pd.date_range(end=NOW.floor("4h") + 20 * BAR, periods=1300, freq="4h", tz="UTC")
        rng = np.random.default_rng(1)
        self.px = {f"{b}/USDT": 100 * np.cumprod(k * np.exp(rng.normal(0, .004, 1300)))
                   for b, k in (("BTC", 1.0008), ("ETH", 1.0015), ("SOL", 1.002))}

    def fetch_ohlcv(self, sym, tf, since, limit):
        if sym == self.broken:
            raise OSError("rete")
        return [[int(t.timestamp() * 1000), p, p, p, p, 1e6] for t, p in zip(self.idx, self.px[sym])
                if t.timestamp() * 1000 >= since][:limit]


@pytest.fixture
def live_market(cfg, monkeypatch):
    monkeypatch.setattr(market_mod.time, "sleep", lambda s: None)
    m = ExchangeMarket.__new__(ExchangeMarket)
    m.cfg, m.ex, m._candles, m._failed, m.markets = cfg, FakeExchange(), {}, set(), {}
    m.symbols = {b: f"{b}/USDT" for b in ("BTC", "ETH", "SOL")}
    m.quotes = lambda bases=None: {b: Quote(99.9, 100.1, 100.0) for b in (bases or m.symbols)}
    m.eur_per_quote = lambda: None
    m.amount_step = lambda b: (1e-8, 0.0)
    return m


@pytest.fixture
def eng(cfg, live_market):
    store = Store(cfg.db_path)
    e = Engine(cfg, store, live_market, PaperBroker(store, cfg.fee, cfg.slippage, 100.0, market=live_market))
    e.tick(NOW)
    assert "SOL" in e.broker.balances()[1]
    return e


def alerts(e):
    return [m["text"] for m in e.store.pending() if m["category"] == "alert"]


def test_missing_candles_wait_then_hold(eng, live_market):
    held, last = eng.broker.balances()[1]["SOL"], eng.state()["last_bar"]
    live_market.ex.broken = "SOL/USDT"
    eng.tick(NOW + BAR)                                   # appena chiusa la candela: aspetta
    assert eng.state()["last_bar"] == last
    eng.tick(NOW + BAR + pd.Timedelta(minutes=25))        # troppo tardi: decide, ma non tocca SOL
    assert eng.state()["last_bar"] != last
    assert eng.broker.balances()[1]["SOL"] == held
    assert not eng.store.events(level="error")


def test_missing_candles_recover(eng, live_market):
    live_market.ex.broken = "SOL/USDT"
    eng.tick(NOW + BAR)
    live_market.ex.broken = None
    eng.tick(NOW + BAR + pd.Timedelta(seconds=30))
    assert pd.Timestamp(eng.state()["last_bar"]) == NOW.floor("4h")


def test_missing_price_is_not_a_crash(eng, live_market):
    before = eng.valuation()["equity"]
    q = live_market.quotes
    live_market.quotes = lambda bases=None: {b: v for b, v in q(bases).items() if b != "SOL"}
    live_market._candles["SOL"].loc[:, "close"] = 100.0
    eng.snapshot(NOW)
    assert not eng.state()["stopped"]
    assert abs(eng.stats()["equity"] / before - 1) < 0.01


def test_emergency_without_network_retries(eng, live_market):
    q = live_market.quotes

    def down(bases=None):
        raise OSError("rete assente")
    live_market.quotes = down
    eng.emergency_stop("prova")
    assert eng.state()["stopped"] and eng.broker.balances()[1]
    assert any("Non ancora venduto" in t for t in alerts(eng))
    live_market.quotes = q
    eng.tick(NOW + pd.Timedelta(minutes=1))
    assert eng.broker.balances()[1] == {} and not eng.state()["liquidate"]
    assert any("completata" in t for t in alerts(eng))


def test_mode_change_starts_clean(eng, cfg, live_market, tmp_path):
    store = eng.store
    store.set("mode", "paper"); store.set("owner_id", 42)
    st = eng.state(); st["peak_equity"] = 200.0; eng.save_state(st)
    sim = store.trade_count("paper")
    store.begin_mode("live")
    assert list(tmp_path.glob("archivio-paper-*.db")) and store.get("owner_id") == 42
    old = Store(str(next(tmp_path.glob("archivio-paper-*.db"))))
    assert old.get("state")["peak_equity"] == 200.0

    class Real(PaperBroker):
        mode = "live"
    cfg.mode = "live"
    e = Engine(cfg, store, live_market, Real(store, cfg.fee, cfg.slippage, 150.0, market=live_market))
    e.tick(NOW)
    st = e.state()
    assert not st["stopped"] and st["initial_capital"] == 150.0
    assert store.trade_count() == sim + store.trade_count("live")
    assert {t["mode"] for t in store.trades(mode="live")} == {"live"}
    n = len(list(tmp_path.glob("archivio-*")))
    store.begin_mode("live")                               # un riavvio non azzera nulla
    assert e.state()["start_time"] and len(list(tmp_path.glob("archivio-*"))) == n


class FakeOKX:
    has = {"createMarketBuyOrderWithCost": True}

    def __init__(self, cash):
        self.cash, self.polls = cash, 0

    def amount_to_precision(self, s, q): return q
    def cost_to_precision(self, s, q): return q
    def fetch_balance(self): return {"free": {"USDT": self.cash}, "total": {}}

    def create_market_buy_order_with_cost(self, s, cost):
        if cost * 1.001 > self.cash:
            raise RuntimeError("saldo insufficiente")
        self.cash -= cost * 1.001
        self.cost, self.polls = cost, 0
        return {"id": "1"}

    def fetch_order(self, oid, s):
        self.polls += 1
        if self.polls < 3:                                 # l'esito arriva con un po' di ritardo
            return {"status": "open", "filled": 0}
        return {"status": "closed", "filled": self.cost / 100, "average": 100.0}


def test_live_buys_fit_cash_and_wait_fill(cfg, tmp_path, monkeypatch):
    monkeypatch.setattr(broker_mod.time, "sleep", lambda s: None)
    b = LiveBroker.__new__(LiveBroker)
    b.ex, b.cfg, b.store = FakeOKX(99.8), cfg, Store(str(tmp_path / "x.db"))
    b.market = SimpleNamespace(symbols={"BTC": "BTC/USDT", "SOL": "SOL/USDT"})
    q = Quote(99.9, 100.1, 100.0)
    fills = b.execute([Order("BTC", "buy", 50.0), Order("SOL", "buy", 50.0)], {"BTC": q, "SOL": q})
    assert len(fills) == 2 and b.ex.cash >= 0 and not b.store.events(level="error")


def test_live_refused_until_ready(cfg, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("builtins.input", lambda *_: "HO CAPITO I RISCHI")
    with pytest.raises(SystemExit) as e:
        cli.cmd_live(cfg, None)
    assert "non è ancora superata" in str(e.value)
    s = Store(cfg.db_path)
    assert not s.get("live_confirmed")
    s.set("ready_passed", "2027-02-01")
    cli.cmd_live(cfg, None)
    assert s.get("live_confirmed") is True


def test_live_without_confirmation_exits_cleanly(cfg, monkeypatch):
    monkeypatch.setattr(market_mod.ExchangeMarket, "__init__", lambda self, c: None)
    monkeypatch.setattr(market_mod.ExchangeMarket, "connect", lambda self: self)
    monkeypatch.setattr(cli.time, "sleep", lambda s: None)
    cfg.mode = "live"
    with pytest.raises(SystemExit) as e:
        cli.build(cfg)
    assert e.value.code == 2


def test_prune_keeps_hourly_history(tmp_path):
    s = Store(str(tmp_path / "p.db"))
    t0 = pd.Timestamp.now(tz="UTC").floor("1h") - pd.Timedelta(days=90)
    for i in range(24):
        s.add_equity((t0 + pd.Timedelta(minutes=5 * i)).isoformat(), 100 + i, 0, 0)
    now = pd.Timestamp.now(tz="UTC")
    for i in range(5):
        s.add_equity((now - pd.Timedelta(minutes=5 * i)).isoformat(), 1, 0, 0)
    s.prune()
    assert len(s.equity_rows()) == 2 + 5
