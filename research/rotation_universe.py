"""Rotazione su universo ALLARGATO (20 cripto, incluse LUNA e FTT crollate e MATIC rinominata)
con filtro di liquidità 'del momento': sono ammesse solo le N cripto con più volume negli ultimi 30 giorni.
Toglie il bias di sopravvivenza dei test precedenti."""
from __future__ import annotations

import itertools
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cryptobot.history import load  # noqa: E402
from cryptobot.strategies import align_regime, btc_regime  # noqa: E402
from walkforward import summary, walk_forward  # noqa: E402

UNIVERSE = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "DOGEUSDT", "ADAUSDT", "AVAXUSDT",
            "LINKUSDT", "LTCUSDT", "LUNAUSDT", "FTTUSDT", "MATICUSDT", "DOTUSDT", "ATOMUSDT", "UNIUSDT",
            "FILUSDT", "ETCUSDT", "TRXUSDT", "NEARUSDT"]
COST = 0.0013


def split_on_gaps(df: pd.DataFrame, name: str, tf: str, max_gap_days=3) -> dict:
    """Divide una serie quando ci sono buchi lunghi (delisting / rilancio): sono asset diversi."""
    gaps = df.index.to_series().diff() > pd.Timedelta(days=max_gap_days)
    seg = gaps.cumsum()
    return {f"{name}#{i}" if i else name: g for i, g in df.groupby(seg)}


def matrices(tf):
    closes, dvol = {}, {}
    for c in UNIVERSE:
        for nm, d in split_on_gaps(load(c, tf), c, tf).items():
            closes[nm] = d["close"]
            dvol[nm] = d["close"] * d["volume"]
    return pd.DataFrame(closes), pd.DataFrame(dvol)


def rotation(closes, dvol, reg, lookback, k, rebalance, top_liq, bars_day):
    mom = closes.pct_change(lookback, fill_method=None)
    rets = closes.pct_change(fill_method=None).fillna(0.0)
    liq = dvol.rolling(30 * bars_day, min_periods=10 * bars_day).mean()
    liq_rank = liq.rank(axis=1, ascending=False)
    ok = (liq_rank <= top_liq) & mom.notna() & closes.notna()
    m = mom.where(ok)
    rank = m.rank(axis=1, ascending=False)
    elig = (m > 0) & (rank <= k) & reg.values[:, None]
    w = elig.astype(float) / k
    mask = np.zeros(len(w), bool); mask[::rebalance] = True
    w = w.where(pd.Series(mask, index=w.index), np.nan).ffill().fillna(0.0)
    # se un asset smette di esistere mentre lo teniamo, la posizione si chiude lì
    w = w.where(closes.notna(), 0.0)
    w_exec = w.shift(1).fillna(0.0)
    gross = (w_exec * rets).sum(axis=1)
    turnover = w_exec.diff().abs().sum(axis=1).fillna(0.0)
    return gross - turnover * COST


def main():
    res = {}
    rows = []
    for tf in ["4h", "8h", "1D"]:
        closes, dvol = matrices(tf)
        reg = align_regime(btc_regime(load("BTCUSDT", "1D"), 50), closes.index)
        bd = {"4h": 6, "8h": 3, "1D": 1}[tf]
        for lb, k, rb, top in itertools.product([7, 14, 30, 60], [2, 3], [bd, 7 * bd], [10, 20]):
            r = rotation(closes, dvol, reg, lb * bd, k, rb, top, bd)
            d = (1 + r).resample("1D").prod() - 1
            key = ("rotation", tf, top, repr(dict(lookback_d=lb, k=k, rebalance=rb, top_liq=top)))
            res[key] = d.to_frame("p")
            s = summary(d.loc["2022-07-01":], str(key)); s["top"] = top; rows.append(s)
    t = pd.DataFrame(rows)
    print("Distribuzione su tutte le configurazioni (2022-07 -> 2026-12):")
    print(t.groupby("top")[["sharpe", "cagr", "max_dd"]].describe().T.to_string(float_format=lambda x: f"{x:+.3f}"))
    for top in [10, 20]:
        keys = [k for k in res if k[2] == top]
        oos, picks = walk_forward(res, keys)
        avg = pd.concat([res[k]["p"] for k in keys], axis=1).mean(axis=1).loc[oos.index[0]:]
        print(f"\nUniverso: top {top} per liquidità")
        print(pd.DataFrame([summary(oos, "WF scelta migliore"), summary(avg, "media di tutte le config")])
              .to_string(index=False, float_format=lambda x: f"{x:+.3f}"))
        print(((1 + oos).resample("YE").prod() - 1).to_string(float_format=lambda x: f"{x:+.1%}"))
    pd.to_pickle(res, Path(__file__).resolve().parent / "results" / "rot_universe.pkl")


if __name__ == "__main__":
    main()
