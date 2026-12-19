"""Laboratorio: mappa iniziale di tutte le strategie candidate su tutto lo storico.

Serve solo a capire QUALI famiglie di strategie hanno un vantaggio dopo i costi.
La scelta finale avviene con la validazione walk-forward (research/walkforward.py).
"""
from __future__ import annotations

import itertools
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cryptobot.backtest import metrics, run  # noqa: E402
from cryptobot.history import load  # noqa: E402
from cryptobot.strategies import STRATEGIES, align_regime, btc_regime  # noqa: E402

COINS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT",
         "DOGEUSDT", "ADAUSDT", "AVAXUSDT", "LINKUSDT", "LTCUSDT"]
TIMEFRAMES = ["15min", "1h", "4h"]
OUT = Path(__file__).resolve().parent / "results"


def grid(d: dict) -> list[dict]:
    keys = list(d)
    return [dict(zip(keys, v)) for v in itertools.product(*d.values())]


GRIDS = {
    "breakout": grid({"n": [20, 50, 100], "trend": [0, 200], "trail": [2.0, 3.0, 4.0]}),
    "ema_cross": [dict(fast=f, slow=s, trail=t, stop=st)
                  for (f, s) in [(10, 50), (20, 100), (50, 200)] for t in [0.0, 3.0] for st in [2.0, 4.0]],
    "mean_reversion": grid({"k": [2.0, 2.5], "rsi_max": [25, 35], "trend": [0, 200],
                            "stop": [2.0, 3.0], "max_bars": [24, 72]}),
    "rsi2": grid({"level": [5, 10], "trend": [100, 200], "exit_sma": [5, 10], "max_bars": [12, 48]}),
    "momentum": grid({"lookback": [24, 72, 168], "thresh": [0.0, 0.05], "trail": [3.0, 5.0]}),
}

_cache: dict = {}


def _data(coin, tf):
    key = (coin, tf)
    if key not in _cache:
        _cache[key] = load(coin, tf)
    return _cache[key]


def _regime():
    if "regime" not in _cache:
        _cache["regime"] = btc_regime(load("BTCUSDT", "1D"), 50)
    return _cache["regime"]


def job(args):
    coin, tf = args
    df = _data(coin, tf)
    reg = align_regime(_regime(), df.index)
    rows = []
    for name, g in GRIDS.items():
        for p in g:
            for use_reg in (False, True):
                sig = STRATEGIES[name](df, **p, regime=reg if use_reg else None)
                r = run(df, sig)
                m = metrics(r.returns, r.trades, r.position)
                rows.append({"strategia": name, "params": repr(p), "tf": tf, "regime": use_reg,
                             "coin": coin, **m})
    return rows


def main():
    OUT.mkdir(exist_ok=True)
    jobs = [(c, tf) for tf in TIMEFRAMES for c in COINS]
    rows = []
    with ProcessPoolExecutor(4) as ex:
        for i, part in enumerate(ex.map(job, jobs), 1):
            rows += part
            print(f"{i}/{len(jobs)}", end=" ", flush=True)
    res = pd.DataFrame(rows)
    res.to_csv(OUT / "landscape_raw.csv", index=False)
    agg = (res.groupby(["strategia", "params", "tf", "regime"])
              .agg(sharpe=("sharpe", "mean"), sharpe_min=("sharpe", "min"), cagr=("cagr", "median"),
                   max_dd=("max_dd", "mean"), coin_pos=("totale", lambda s: (s > 0).mean()),
                   op_mese=("op_al_mese", "mean"), pf=("profit_factor", "median"),
                   media_op=("media_op", "mean"), espos=("esposizione", "mean"))
              .reset_index().sort_values("sharpe", ascending=False))
    agg.to_csv(OUT / "landscape.csv", index=False)
    pd.set_option("display.width", 250); pd.set_option("display.max_colwidth", 70)
    print("\n\nMIGLIORI 30 (media su 10 cripto, tutto lo storico 2021-2026):")
    print(agg.head(30).to_string(index=False, float_format=lambda x: f"{x:.3f}"))
    print("\nMIGLIORE PER FAMIGLIA E TIMEFRAME:")
    best = agg.sort_values("sharpe", ascending=False).groupby(["strategia", "tf"]).head(1)
    print(best.to_string(index=False, float_format=lambda x: f"{x:.3f}"))


if __name__ == "__main__":
    main()
