"""Replay: rigioca la storia con il MOTORE VERO del bot (stessi ordini, commissioni, arrotondamenti,
fasce di ribilanciamento, freni di rischio) per verificare che il bot dal vivo si comporti come i test.

Uso: python research/replay.py --start 2022-07-01 --capital 100 --risk equilibrato
"""
from __future__ import annotations

import argparse
import sys
import tempfile
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cryptobot.broker import PaperBroker  # noqa: E402
from cryptobot.config import Config  # noqa: E402
from cryptobot.engine import Engine  # noqa: E402
from cryptobot.history import load  # noqa: E402
from cryptobot.market import BAR, HistoricalMarket  # noqa: E402
from cryptobot.store import Store  # noqa: E402
from cryptobot.strategy import StrategyParams, compute, decision_at  # noqa: E402
from rotation_universe import UNIVERSE, split_on_gaps  # noqa: E402
from walkforward import summary  # noqa: E402


class PrecomputedSource:
    def __init__(self, closes, dvol, btc):
        self.args = (closes, dvol, btc)
        self.cache = {}

    def decide(self, bar, params: StrategyParams):
        if params.risk_level not in self.cache:
            self.cache[params.risk_level] = compute(*self.args, params)
        return decision_at(self.cache[params.risk_level], bar, params)


def build_data(tf="4h"):
    closes, dvol, opens = {}, {}, {}
    for c in UNIVERSE:
        for nm, d in split_on_gaps(load(c, tf), c, tf).items():
            base = nm.replace("USDT", "")
            closes[base], dvol[base], opens[base] = d["close"], d["close"] * d["volume"], d["open"]
    closes, dvol, opens = pd.DataFrame(closes), pd.DataFrame(dvol), pd.DataFrame(opens)
    btc = load("BTCUSDT", "1D")["close"]
    return closes, dvol, opens, btc


def replay(start="2022-07-01", end=None, capital=100.0, risk="equilibrato", fee=0.001, slip=0.0005,
           band=Config.rebalance_band, min_order=Config.min_order, brake=True, data=None, verbose=True):
    closes, dvol, opens, btc = data or build_data()
    tmp = tempfile.mkdtemp()
    cfg = Config(initial_capital=capital, fee=fee, slippage=slip, rebalance_band=band, min_order=min_order,
                 risk_level=risk, db_path=f"{tmp}/replay.db", data_dir=tmp)
    store = Store(cfg.db_path)
    market = HistoricalMarket(closes, dvol, opens, btc)
    broker = PaperBroker(store, fee, slip, capital, market=None)
    eng = Engine(cfg, store, market, broker, source=PrecomputedSource(closes, dvol, btc), notify=False)
    if not brake:
        import cryptobot.engine as E
        E.BRAKE = {k: 0.99 for k in E.BRAKE}
    bars = closes.loc[start:end].index[:-1]
    t0 = time.time()
    for bar in bars:
        market.set_time(bar)
        now = bar + BAR + pd.Timedelta(seconds=30)
        eng.on_new_bar(bar, now)
        eng.snapshot(now, quotes=market.quotes())
    rows = store.equity_rows()
    eq = pd.Series([r["equity"] for r in rows], index=pd.to_datetime([r["time"] for r in rows]))
    d = eq.resample("1D").last().ffill().pct_change().dropna()
    trades = store.trades(limit=10**7)
    res = summary(d, f"replay {risk}")
    res.update(finale=eq.iloc[-1], operazioni=len(trades), commissioni=store.fees_total(),
               sec=time.time() - t0)
    if verbose:
        print(pd.DataFrame([res]).to_string(index=False, float_format=lambda x: f"{x:+.3f}"))
        print(((1 + d).resample("YE").prod() - 1).to_string(float_format=lambda x: f"{x:+.1%}"))
    return res, eq, store


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2022-07-01")
    ap.add_argument("--end", default=None)
    ap.add_argument("--capital", type=float, default=100.0)
    ap.add_argument("--risk", default="equilibrato")
    ap.add_argument("--band", type=float, default=Config.rebalance_band)
    a = ap.parse_args()
    replay(a.start, a.end, a.capital, a.risk, band=a.band)
