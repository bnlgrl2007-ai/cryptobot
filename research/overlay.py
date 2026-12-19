"""Ensemble di rotazione (media di più configurazioni) + freni di rischio a livello di portafoglio."""
import itertools, sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cryptobot.history import load
from cryptobot.strategies import align_regime, btc_regime
from rotation_universe import matrices, rotation
from walkforward import summary

def ensemble(tf="4h", lbs=(7, 14, 30, 60), ks=(2, 3), reb_days=1, top=10):
    closes, dvol = matrices(tf)
    reg = align_regime(btc_regime(load("BTCUSDT", "1D"), 50), closes.index)
    bd = {"4h": 6, "8h": 3, "1D": 1}[tf]
    rs = [rotation(closes, dvol, reg, lb * bd, k, reb_days * bd, top, bd) for lb in lbs for k in ks]
    r = pd.concat(rs, axis=1).mean(axis=1)
    return (1 + r).resample("1D").prod() - 1

def vol_target(d, target, win=20, cap=1.0):
    vol = d.rolling(win, min_periods=5).std() * np.sqrt(365)
    scale = (target / vol).clip(upper=cap).shift(1).fillna(cap)
    scale = scale.where(vol.shift(1) > 0, cap)
    return d * scale, scale

def dd_brake(d, limit=0.2, scale=0.5):
    eq, peak, out = 1.0, 1.0, []
    for x in d:
        s = scale if eq / peak - 1 < -limit else 1.0
        eq *= 1 + s * x; peak = max(peak, eq); out.append(s * x)
    return pd.Series(out, d.index)

if __name__ == "__main__":
    base = ensemble()
    oos = base.loc["2022-07-01":]
    full = base.loc["2021-03-01":]
    wf = pd.read_pickle("results/wf_results_0.001_0.0003.pkl")["ENSEMBLE"][0]
    rows = [summary(oos, "rotazione ensemble 4h (base)")]
    for t in [0.3, 0.4, 0.5, 0.6]:
        rows.append(summary(vol_target(base, t)[0].loc["2022-07-01":], f"  + vol target {t:.0%}"))
    rows.append(summary(dd_brake(oos, 0.2, 0.5), "  + freno DD 20%->50%"))
    tr = wf.reindex(oos.index).fillna(0)
    for a in [0.5, 0.7]:
        rows.append(summary(a * oos + (1 - a) * tr, f"  {a:.0%} rotazione + {1-a:.0%} trend"))
        rows.append(summary(vol_target(a * base + (1 - a) * wf.reindex(base.index).fillna(0), 0.4)[0].loc["2022-07-01":],
                            f"  {a:.0%} rot + {1-a:.0%} trend + vol 40%"))
    for tf in ["8h", "1D"]:
        rows.append(summary(ensemble(tf).loc["2022-07-01":], f"rotazione ensemble {tf}"))
    print(pd.DataFrame(rows).to_string(index=False, float_format=lambda x: f"{x:+.3f}"))
    print("\nPeriodo intero 2021-03 -> 2026-12 (include il periodo usato per esplorare: ottimistico)")
    print(pd.DataFrame([summary(full, "base"), summary(vol_target(base, 0.4)[0].loc["2021-03-01":], "vol 40%")]).to_string(index=False, float_format=lambda x: f"{x:+.3f}"))
    print(((1 + vol_target(base, 0.4)[0]).resample("YE").prod() - 1).to_string(float_format=lambda x: f"{x:+.1%}"))
