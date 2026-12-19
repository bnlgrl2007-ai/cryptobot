import pandas as pd

import cryptobot.engine as E
from cryptobot import explain
from cryptobot.broker import PaperBroker
from cryptobot.engine import Engine
from cryptobot.market import BAR, HistoricalMarket
from cryptobot.store import Store
from tests.conftest import make_market_data


def run_engine(cfg, data, start_bar=900, n=300, store=None):
    closes, dvol, opens, btc = data
    store = store or Store(cfg.db_path)
    m = HistoricalMarket(closes, dvol, opens, btc)
    br = PaperBroker(store, cfg.fee, cfg.slippage, cfg.initial_capital)
    eng = Engine(cfg, store, m, br)
    for bar in closes.index[start_bar:start_bar + n]:
        m.set_time(bar)
        now = bar + BAR + pd.Timedelta(seconds=30)
        eng.tick(now)
    return eng, m


def test_engine_trades_and_consistency(cfg, market_data):
    eng, m = run_engine(cfg, market_data)
    assert eng.store.trade_count() > 0
    cash, pos = eng.broker.balances()
    assert cash >= -1e-9
    assert all(q > 0 for q in pos.values())
    s = eng.stats()
    assert s["equity"] > 0
    st = eng.state()
    assert st["last_bar"] is not None
    # i messaggi sono stati preparati
    cats = {m_["category"] for m_ in eng.store.pending()}
    assert {"detail", "trade"} <= cats


def test_restart_resumes(cfg, market_data):
    eng, _ = run_engine(cfg, market_data, n=60)
    last = eng.state()["last_bar"]
    trades = eng.store.trade_count()
    eng2, _ = run_engine(cfg, market_data, start_bar=900 + 60, n=30, store=eng.store)
    assert pd.Timestamp(eng2.state()["last_bar"]) > pd.Timestamp(last)
    assert eng2.store.trade_count() >= trades
    assert eng2.state()["start_time"] == eng.state()["start_time"]


def test_pause_blocks_trading(cfg, market_data):
    eng, m = run_engine(cfg, market_data, n=40)
    eng.pause(True)
    before = eng.store.trade_count()
    closes = market_data[0]
    for bar in closes.index[940:1000]:
        m.set_time(bar)
        eng.tick(bar + BAR + pd.Timedelta(seconds=30))
    assert eng.store.trade_count() == before
    eng.pause(False)
    assert not eng.state()["paused"]


def test_emergency_stop_sells_everything(cfg, market_data):
    eng, m = run_engine(cfg, market_data, n=200)
    eng.emergency_stop("test")
    cash, pos = eng.broker.balances()
    assert pos == {}
    assert eng.state()["stopped"] and eng.state()["paused"]
    assert any(x["category"] == "alert" for x in eng.store.pending())


def test_brake_triggers_on_big_drawdown(cfg, market_data):
    eng, m = run_engine(cfg, market_data, n=200)
    st = eng.state(); st["peak_equity"] = eng.stats()["equity"] * 3; eng.save_state(st)
    eng.risk_checks(eng.stats()["equity"], pd.Timestamp("2026-01-01", tz="UTC"))
    assert eng.state()["stopped"]


def test_dd_warning_once(cfg, market_data):
    eng, m = run_engine(cfg, market_data, n=100)
    eq = eng.stats()["equity"]
    st = eng.state(); st["peak_equity"] = eq / 0.85; eng.save_state(st)
    now = pd.Timestamp("2026-01-01", tz="UTC")
    eng.risk_checks(eq, now); eng.risk_checks(eq, now)
    alerts = [x for x in eng.store.pending() if x["category"] == "alert" and "sceso" in x["text"]]
    assert len(alerts) == 1


def test_daily_report_and_readiness(cfg, market_data):
    eng, m = run_engine(cfg, market_data, n=300)
    reports = [x for x in eng.store.pending() if "Riepilogo del" in x["text"]]
    assert len(reports) >= 40
    rd = eng.readiness(pd.Timestamp(eng.state()["last_snapshot"]))
    assert len(rd["checks"]) == 5
    assert rd["checks"][0][1]   # oltre 42 giorni


def test_cards_render(cfg, market_data):
    eng, m = run_engine(cfg, market_data, n=120)
    now = pd.Timestamp(eng.state()["last_snapshot"])
    for text in (explain.status_card(eng, now), explain.portfolio_card(eng), explain.trades_card(eng),
                 explain.why_card(eng), explain.daily_report(eng, now), explain.weekly_report(eng, now),
                 explain.health_check(eng, now), explain.readiness_card(eng.readiness(now))):
        assert len(text) < 4096
        assert "nan" not in text.lower().replace("finanza", "")


def test_pause_during_tick_is_not_lost(cfg, market_data):
    """Una pausa chiesta da Telegram mentre il motore lavora non deve andare persa."""
    import threading
    import time as _t
    eng, m = run_engine(cfg, market_data, n=20)
    closes = market_data[0]
    orig = eng.source.decide

    def slow_decide(bar, p):
        _t.sleep(0.5)
        return orig(bar, p)
    eng.source.decide = slow_decide
    bar = closes.index[920]
    m.set_time(bar)
    th = threading.Thread(target=eng.tick, args=(bar + BAR + pd.Timedelta(seconds=30),))
    th.start()
    _t.sleep(0.1)
    eng.pause(True)          # arriva durante il ciclo
    th.join()
    assert eng.state()["paused"] is True
