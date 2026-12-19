"""Strategie candidate (solo acquisto, niente leva).

Ogni strategia è una funzione `f(df, **params) -> Signals`. Le stesse funzioni vengono usate
nei test storici e dal bot dal vivo, quindi ciò che si testa è esattamente ciò che si esegue.
`regime` (opzionale) è una serie booleana allineata a df: True quando il mercato generale
(Bitcoin) è in tendenza positiva; se presente, si entra solo quando è True.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import indicators as ind
from .backtest import Signals


def _gate(entry: pd.Series, regime: pd.Series | None) -> pd.Series:
    return entry & regime.reindex(entry.index).fillna(False).astype(bool) if regime is not None else entry


def breakout(df, n=40, trend=200, trail=3.0, stop=None, regime=None) -> Signals:
    """Rottura del massimo delle ultime n candele, in un trend positivo. Uscita con trailing stop ATR."""
    a = ind.atr(df, 14)
    e = df["close"] > ind.donchian_high(df, n)
    if trend:
        e &= df["close"] > ind.ema(df["close"], trend)
    x = df["close"] < ind.donchian_low(df, max(n // 2, 5))
    return Signals(_gate(e, regime).to_numpy(), x.to_numpy(), a.to_numpy(),
                   stop_mult=stop or trail, trail_mult=trail)


def ema_cross(df, fast=20, slow=100, trail=0.0, stop=3.0, regime=None) -> Signals:
    """Media veloce sopra la lenta = trend rialzista."""
    a = ind.atr(df, 14)
    f, s = ind.ema(df["close"], fast), ind.ema(df["close"], slow)
    up = f > s
    e = up & ~up.shift(1, fill_value=False)
    x = ~up
    return Signals(_gate(e, regime).to_numpy(), x.to_numpy(), a.to_numpy(),
                   stop_mult=stop, trail_mult=trail)


def mean_reversion(df, n=20, k=2.0, rsi_max=30, trend=200, stop=3.0, max_bars=48, regime=None) -> Signals:
    """Compra gli eccessi di ribasso (sotto la banda di Bollinger + RSI basso) dentro un trend positivo.
    Esce quando il prezzo torna alla media."""
    a = ind.atr(df, 14)
    lo, mid, _ = ind.bollinger(df["close"], n, k)
    r = ind.rsi(df["close"], 14)
    e = (df["close"] < lo) & (r < rsi_max)
    if trend:
        e &= df["close"] > ind.ema(df["close"], trend)
    x = df["close"] > mid
    return Signals(_gate(e, regime).to_numpy(), x.to_numpy(), a.to_numpy(),
                   stop_mult=stop, max_bars=max_bars)


def rsi2(df, level=10, trend=200, exit_sma=5, stop=3.0, max_bars=24, regime=None) -> Signals:
    """RSI a 2 periodi molto basso (calo brusco) in trend positivo; esce sopra la media a 5."""
    a = ind.atr(df, 14)
    r = ind.rsi(df["close"], 2)
    e = (r < level) & (df["close"] > ind.sma(df["close"], trend))
    x = df["close"] > ind.sma(df["close"], exit_sma)
    return Signals(_gate(e, regime).to_numpy(), x.to_numpy(), a.to_numpy(),
                   stop_mult=stop, max_bars=max_bars)


def momentum(df, lookback=48, thresh=0.0, trend=200, trail=3.0, regime=None) -> Signals:
    """Rendimento delle ultime `lookback` candele positivo e sopra soglia, prezzo sopra la media."""
    a = ind.atr(df, 14)
    roc = df["close"].pct_change(lookback)
    up = (roc > thresh) & (df["close"] > ind.ema(df["close"], trend))
    e = up & ~up.shift(1, fill_value=False)
    x = roc < 0
    return Signals(_gate(e, regime).to_numpy(), x.to_numpy(), a.to_numpy(),
                   stop_mult=trail, trail_mult=trail)


STRATEGIES = {
    "breakout": breakout,
    "ema_cross": ema_cross,
    "mean_reversion": mean_reversion,
    "rsi2": rsi2,
    "momentum": momentum,
}


def btc_regime(btc: pd.DataFrame, days: int = 50) -> pd.Series:
    """True quando Bitcoin chiude (giornaliero) sopra la sua media mobile a `days` giorni.
    Il valore del giorno D è usato solo dal giorno D+1 (niente sbirciate nel futuro)."""
    d = btc["close"].resample("1D").last()
    ok = (d > d.rolling(days, min_periods=days).mean()).shift(1, fill_value=False)
    return ok


def align_regime(regime_daily: pd.Series, index: pd.DatetimeIndex) -> pd.Series:
    return regime_daily.reindex(index, method="ffill").fillna(False).astype(bool)
