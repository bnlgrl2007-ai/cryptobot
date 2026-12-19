"""Test della rotazione 'momentum' tra cripto: tiene le K cripto più forti (rendimento recente),
solo se in salita e solo se il mercato generale (BTC) è positivo. Ribilancia a ogni candela.
Validazione walk-forward come per le altre strategie."""
from __future__ import annotations

import itertools
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cryptobot.history import load  # noqa: E402
from cryptobot.strategies import align_regime, btc_regime  # noqa: E402
from walkforward import COINS, score, summary  # noqa: E402

COST = 0.0013  # commissione + slippage per lato


def rotation_returns(closes: pd.DataFrame, reg: pd.Series, lookback: int, k: int, rebalance: int,
                     use_reg: bool) -> pd.Series:
    mom = closes.pct_change(lookback)
    rets = closes.pct_change().fillna(0.0)
    rank = mom.rank(axis=1, ascending=False)
    elig = (mom > 0) & (rank <= k)
    if use_reg:
        elig = elig & reg.values[:, None]
    w = elig.astype(float) / k
    # ribilancio solo ogni `rebalance` candele: tra un ribilancio e l'altro i pesi restano fissi
    mask = np.zeros(len(w), bool); mask[::rebalance] = True
    w = w.where(pd.Series(mask, index=w.index), np.nan).ffill().fillna(0.0)
    w_exec = w.shift(1).fillna(0.0)                 # decisione a chiusura, esecuzione dopo
    gross = (w_exec * rets).sum(axis=1)
    turnover = w_exec.diff().abs().sum(axis=1).fillna(0.0)
    return gross - turnover * COST


def main():
    res = {}
    for tf in ["4h", "8h", "1D"]:
        closes = pd.DataFrame({c: load(c, tf)["close"] for c in COINS}).ffill()
        reg = align_regime(btc_regime(load("BTCUSDT", "1D"), 50), closes.index)
        bars_day = {"4h": 6, "8h": 3, "1D": 1}[tf]
        for lb_days, k, rb, ur in itertools.product([7, 14, 30, 60], [1, 2, 3], [1, bars_day, 7 * bars_day], [False, True]):
            r = rotation_returns(closes, reg, lb_days * bars_day, k, rb, ur)
            d = (1 + r).resample("1D").prod() - 1
            res[("rotation", tf, ur, repr(dict(lookback_d=lb_days, k=k, rebalance=rb)))] = d.to_frame("p")
    from walkforward import walk_forward
    oos, picks = walk_forward(res, list(res))
    print(pd.DataFrame([summary(oos, "WF rotazione")]).to_string(index=False, float_format=lambda x: f"{x:+.3f}"))
    print(picks.to_string(index=False))
    print(((1 + oos).resample("YE").prod() - 1).to_string(float_format=lambda x: f"{x:+.1%}"))
    pd.to_pickle(oos, Path(__file__).resolve().parent / "results" / "wf_rotation.pkl")


if __name__ == "__main__":
    main()
