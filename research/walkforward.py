"""Validazione walk-forward: il test più onesto possibile su dati storici.

Per ogni finestra: si scelgono i parametri migliori guardando SOLO i `train` mesi precedenti,
poi si misura il risultato nei `test` mesi successivi (mai visti). Si ripete scorrendo nel tempo
e si incollano tutti i pezzi "mai visti": quella è la stima realistica di come sarebbe andato il bot.

Portafoglio: capitale diviso in parti uguali tra le cripto (approssimazione; la verifica finale
esatta è fatta con il motore vero del bot in research/replay.py).
"""
from __future__ import annotations

import itertools
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cryptobot.backtest import FEE, SLIPPAGE, daily, run  # noqa: E402
from cryptobot.history import load  # noqa: E402
from cryptobot.strategies import STRATEGIES, align_regime, btc_regime  # noqa: E402

COINS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT",
         "DOGEUSDT", "ADAUSDT", "AVAXUSDT", "LINKUSDT", "LTCUSDT"]
TIMEFRAMES = ["2h", "4h", "8h", "12h"]
OUT = Path(__file__).resolve().parent / "results"


def grid(d):
    return [dict(zip(d, v)) for v in itertools.product(*d.values())]


GRIDS = {
    "ema_cross": [dict(fast=f, slow=s, stop=st, trail=t)
                  for (f, s) in [(10, 50), (20, 100), (30, 150), (50, 200)]
                  for st in [2.0, 3.0, 4.0] for t in [0.0, 4.0]],
    "momentum": grid({"lookback": [48, 96, 168, 336], "thresh": [0.0, 0.05, 0.1], "trail": [4.0, 5.0, 6.0]}),
    "breakout": grid({"n": [50, 100, 150], "trend": [0, 200], "trail": [3.0, 4.0, 5.0]}),
}


def job(args):
    coin, tf, fee, slip = args
    df = load(coin, tf)
    reg = align_regime(btc_regime(load("BTCUSDT", "1D"), 50), df.index)
    out = {}
    for name, g in GRIDS.items():
        for p in g:
            for use_reg in (False, True):
                r = run(df, STRATEGIES[name](df, **p, regime=reg if use_reg else None), fee, slip)
                key = (name, tf, use_reg, repr(p))
                out[key] = daily(r.returns).rename(coin)
    return coin, out


def build_matrix(fee=FEE, slip=SLIPPAGE) -> dict:
    """{(strategia, tf, regime, params): DataFrame giornaliero [giorni x cripto]}"""
    per_key: dict = {}
    jobs = [(c, tf, fee, slip) for tf in TIMEFRAMES for c in COINS]
    with ProcessPoolExecutor(4) as ex:
        for coin, out in ex.map(job, jobs):
            for k, s in out.items():
                per_key.setdefault(k, []).append(s)
    return {k: pd.concat(v, axis=1).fillna(0.0) for k, v in per_key.items()}


def sharpe(d: pd.Series) -> float:
    sd = d.std()
    return float(d.mean() / sd * np.sqrt(365)) if sd > 0 else 0.0


def score(port: pd.Series) -> float:
    """Criterio di scelta: Sharpe, penalizzato se il drawdown è profondo."""
    eq = (1 + port).cumprod()
    dd = (eq / eq.cummax() - 1).min()
    return sharpe(port) + 0.5 * dd   # dd è negativo: -40% => -0.2


def walk_forward(mats: dict, keys: list, train_m=18, test_m=6, start="2021-01-01"):
    first = pd.Timestamp(start, tz="UTC") + pd.DateOffset(months=train_m)
    end = next(iter(mats.values())).index[-1]
    oos, picks = [], []
    t0 = first
    while t0 < end:
        t1 = t0 + pd.DateOffset(months=test_m)
        tr_lo = t0 - pd.DateOffset(months=train_m)
        best, best_s = None, -1e9
        for k in keys:
            port = mats[k].loc[tr_lo:t0 - pd.Timedelta(days=1)].mean(axis=1)
            s = score(port)
            if s > best_s:
                best, best_s = k, s
        seg = mats[best].loc[t0:t1 - pd.Timedelta(days=1)].mean(axis=1)
        oos.append(seg)
        picks.append({"da": t0.date(), "a": (t1 - pd.Timedelta(days=1)).date(), "scelta": best,
                      "score_train": round(best_s, 2), "rend_test": (1 + seg).prod() - 1})
        t0 = t1
    return pd.concat(oos), pd.DataFrame(picks)


def summary(d: pd.Series, label: str) -> dict:
    eq = (1 + d).cumprod()
    yrs = len(d) / 365
    monthly = (1 + d).resample("ME").prod() - 1
    return {"": label, "rend_totale": eq.iloc[-1] - 1, "cagr": eq.iloc[-1] ** (1 / yrs) - 1,
            "max_dd": (eq / eq.cummax() - 1).min(), "sharpe": sharpe(d),
            "mese_medio": monthly.mean(), "mesi_pos": (monthly > 0).mean(),
            "mese_peggiore": monthly.min()}


def main(fee=FEE, slip=SLIPPAGE, tag=""):
    OUT.mkdir(exist_ok=True)
    mats = build_matrix(fee, slip)
    pd.to_pickle(mats, OUT / f"daily_mats{tag}.pkl")
    bench = {}
    for c in COINS:
        d = load(c, "1D")["close"].pct_change().fillna(0)
        bench[c] = d
    bench = pd.DataFrame(bench)
    rows = []
    results = {}
    families = {"ema_cross": None, "momentum": None, "breakout": None}
    for fam in list(families) + ["TUTTE"]:
        keys = [k for k in mats if fam == "TUTTE" or k[0] == fam]
        oos, picks = walk_forward(mats, keys)
        results[fam] = (oos, picks)
        rows.append(summary(oos, f"WF {fam}"))
    # Ensemble: media delle 3 famiglie, ognuna con i suoi parametri scelti walk-forward
    ens = pd.concat([results[f][0] for f in families], axis=1).mean(axis=1)
    results["ENSEMBLE"] = (ens, None)
    rows.append(summary(ens, "WF ensemble 3 famiglie"))
    lo = ens.index[0]
    rows.append(summary(bench["BTCUSDT"].loc[lo:], "Buy&Hold BTC"))
    rows.append(summary(bench.loc[lo:].mean(axis=1), "Buy&Hold 10 cripto"))
    tab = pd.DataFrame(rows)
    pd.set_option("display.width", 250)
    print(f"\nRISULTATI FUORI CAMPIONE (mai visti) {lo.date()} -> {ens.index[-1].date()}  fee={fee} slip={slip}")
    print(tab.to_string(index=False, float_format=lambda x: f"{x:+.3f}"))
    for fam in ["TUTTE", "ema_cross"]:
        print(f"\nScelte walk-forward ({fam}):")
        print(results[fam][1].to_string(index=False))
    yearly = pd.DataFrame({k: (1 + v[0]).resample("YE").prod() - 1 for k, v in results.items()})
    yearly["BTC"] = (1 + bench["BTCUSDT"].loc[lo:]).resample("YE").prod() - 1
    print("\nRendimento per anno:")
    print(yearly.to_string(float_format=lambda x: f"{x:+.1%}"))
    pd.to_pickle(results, OUT / f"wf_results{tag}.pkl")
    return tab


if __name__ == "__main__":
    fee = float(sys.argv[1]) if len(sys.argv) > 1 else FEE
    slip = float(sys.argv[2]) if len(sys.argv) > 2 else SLIPPAGE
    main(fee, slip, tag=f"_{fee}_{slip}")
