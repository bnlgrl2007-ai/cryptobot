"""Motore di simulazione (backtest) realistico per strategie long-only su cripto spot.

Regole di esecuzione (identiche a quelle del bot dal vivo):
  * il segnale è calcolato sulla candela CHIUSA i e l'ordine è eseguito all'apertura della candela i+1;
  * stop-loss e take-profit sono controllati dentro ogni candela; se nella stessa candela vengono
    toccati entrambi si assume, prudenzialmente, che sia scattato lo stop;
  * se il prezzo apre già oltre lo stop (gap), l'uscita avviene al prezzo di apertura;
  * commissioni e slippage sono applicati a ogni acquisto e vendita.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from numba import njit

# Costi di default: OKX livello base (taker 0,10%) + slippage prudenziale 0,03% per lato
FEE = 0.0010
SLIPPAGE = 0.0003

EXIT_REASONS = {0: "segnale", 1: "stop-loss", 2: "take-profit", 3: "trailing-stop", 4: "tempo", 5: "fine-dati"}


@njit(cache=True)
def _simulate(o, h, l, c, atr, entry, exit_, stop_mult, tp_mult, trail_mult, max_bars, fee, slip):
    n = len(c)
    ret = np.zeros(n)            # rendimento della strategia per candela (capitale interamente investito)
    pos_arr = np.zeros(n)        # 1 se in posizione a fine candela
    # registro operazioni: entrata, uscita, prezzo in, prezzo out, motivo
    t_in = np.empty(n, np.int64); t_out = np.empty(n, np.int64)
    p_in = np.empty(n); p_out = np.empty(n); why = np.empty(n, np.int64)
    nt = 0
    in_pos = False
    entry_px = 0.0; stop = 0.0; tp = 0.0; trail = 0.0; bars = 0; start = 0
    prev_val = 1.0               # valore della posizione (relativo) a fine candela precedente

    for i in range(1, n):
        if not in_pos:
            if entry[i - 1] and not np.isnan(atr[i - 1]) and atr[i - 1] > 0:
                # entrata all'apertura di i
                entry_px = o[i] * (1 + slip)
                a = atr[i - 1]
                stop = entry_px - stop_mult * a if stop_mult > 0 else 0.0
                tp = entry_px + tp_mult * stop_mult * a if (tp_mult > 0 and stop_mult > 0) else 1e300
                trail = 0.0
                bars = 0
                start = i
                in_pos = True
                cost = 1.0 + fee                          # capitale speso per unità di valore
                prev_val = 1.0 / cost * (o[i] / entry_px) # valore subito dopo l'acquisto (dopo costi)
                ret[i] = 0.0
                # rendimento della prima candela: da 1 (cash) al valore a chiusura
                cur_stop = max(stop, trail)
                exited = False
                if cur_stop > 0 and l[i] <= cur_stop:
                    px = min(o[i], cur_stop) * (1 - slip)
                    val = (px / entry_px) * (1 - fee) / cost
                    ret[i] = val - 1.0
                    t_in[nt] = start; t_out[nt] = i; p_in[nt] = entry_px; p_out[nt] = px; why[nt] = 1; nt += 1
                    in_pos = False
                    exited = True
                elif h[i] >= tp:
                    px = max(o[i], tp) * (1 - slip)
                    val = (px / entry_px) * (1 - fee) / cost
                    ret[i] = val - 1.0
                    t_in[nt] = start; t_out[nt] = i; p_in[nt] = entry_px; p_out[nt] = px; why[nt] = 2; nt += 1
                    in_pos = False
                    exited = True
                if not exited:
                    val = (c[i] / entry_px) / cost
                    ret[i] = val - 1.0
                    prev_val = val
                    pos_arr[i] = 1.0
                    if trail_mult > 0 and not np.isnan(atr[i]):
                        trail = max(trail, c[i] - trail_mult * atr[i])
                    bars = 1
            continue

        # in posizione all'inizio della candela i
        cost = 1.0 + fee
        reason = -1
        px = 0.0
        if exit_[i - 1]:
            reason = 0; px = o[i] * (1 - slip)
        elif max_bars > 0 and bars >= max_bars:
            reason = 4; px = o[i] * (1 - slip)
        else:
            cur_stop = max(stop, trail)
            if cur_stop > 0 and l[i] <= cur_stop:
                reason = 1 if cur_stop == stop else 3
                px = min(o[i], cur_stop) * (1 - slip)
            elif h[i] >= tp:
                reason = 2; px = max(o[i], tp) * (1 - slip)
        if reason >= 0:
            val = (px / entry_px) * (1 - fee) / cost
            ret[i] = val / prev_val - 1.0
            t_in[nt] = start; t_out[nt] = i; p_in[nt] = entry_px; p_out[nt] = px; why[nt] = reason; nt += 1
            in_pos = False
            # possibile nuova entrata alla candela successiva (gestita al giro dopo)
            continue
        val = (c[i] / entry_px) / cost
        ret[i] = val / prev_val - 1.0
        prev_val = val
        pos_arr[i] = 1.0
        bars += 1
        if trail_mult > 0 and not np.isnan(atr[i]):
            trail = max(trail, c[i] - trail_mult * atr[i])

    if in_pos:
        t_in[nt] = start; t_out[nt] = n - 1; p_in[nt] = entry_px; p_out[nt] = c[n - 1]; why[nt] = 5; nt += 1
    return ret, pos_arr, t_in[:nt], t_out[:nt], p_in[:nt], p_out[:nt], why[:nt]


@dataclass
class Signals:
    """Ciò che una strategia produce: dove entrare, dove uscire e come gestire il rischio."""
    entry: np.ndarray
    exit: np.ndarray
    atr: np.ndarray
    stop_mult: float = 0.0     # stop iniziale = prezzo d'ingresso - stop_mult * ATR
    tp_mult: float = 0.0       # take-profit in multipli del rischio iniziale (R)
    trail_mult: float = 0.0    # trailing stop = massimo delle chiusure - trail_mult * ATR
    max_bars: int = 0          # uscita forzata dopo N candele


@dataclass
class Result:
    returns: pd.Series          # rendimento per candela
    position: pd.Series
    trades: pd.DataFrame

    def equity(self, start: float = 1.0) -> pd.Series:
        return start * (1 + self.returns).cumprod()


def run(df: pd.DataFrame, sig: Signals, fee: float = FEE, slip: float = SLIPPAGE) -> Result:
    o, h, l, c = (df[k].to_numpy(np.float64) for k in ("open", "high", "low", "close"))
    entry = np.nan_to_num(np.asarray(sig.entry, dtype=np.float64)).astype(np.bool_)
    ex = np.nan_to_num(np.asarray(sig.exit, dtype=np.float64)).astype(np.bool_)
    r, p, ti, to, pi, po, why = _simulate(o, h, l, c, np.asarray(sig.atr, np.float64), entry, ex,
                                          float(sig.stop_mult), float(sig.tp_mult), float(sig.trail_mult),
                                          int(sig.max_bars), fee, slip)
    idx = df.index
    trades = pd.DataFrame({
        "entrata": idx[ti], "uscita": idx[to], "prezzo_in": pi, "prezzo_out": po,
        "rendimento": po / pi * (1 - fee) / (1 + fee) - 1,
        "motivo": [EXIT_REASONS[int(w)] for w in why],
        "candele": to - ti,
    })
    return Result(pd.Series(r, idx), pd.Series(p, idx), trades)


# ---------------------------------------------------------------- metriche

def daily(returns: pd.Series) -> pd.Series:
    return (1 + returns).resample("1D").prod() - 1


def metrics(returns: pd.Series, trades: pd.DataFrame | None = None, position: pd.Series | None = None) -> dict:
    d = daily(returns)
    if len(d) < 2:
        return {}
    eq = (1 + d).cumprod()
    years = len(d) / 365.0
    total = eq.iloc[-1] - 1
    cagr = eq.iloc[-1] ** (1 / years) - 1 if eq.iloc[-1] > 0 else -1.0
    dd = (eq / eq.cummax() - 1).min()
    sd = d.std()
    sharpe = d.mean() / sd * np.sqrt(365) if sd > 0 else 0.0
    downside = d[d < 0].std()
    sortino = d.mean() / downside * np.sqrt(365) if downside and downside > 0 else 0.0
    m = {"totale": total, "cagr": cagr, "max_dd": dd, "sharpe": sharpe, "sortino": sortino,
         "calmar": cagr / abs(dd) if dd < 0 else 0.0,
         "mese_medio": (1 + d).resample("ME").prod().sub(1).mean(),
         "mesi_positivi": ((1 + d).resample("ME").prod() > 1).mean()}
    if trades is not None:
        tr = trades["rendimento"]
        gains, losses = tr[tr > 0].sum(), -tr[tr < 0].sum()
        m.update({"operazioni": len(tr), "op_al_mese": len(tr) / max(years * 12, 1e-9),
                  "vincenti": (tr > 0).mean() if len(tr) else 0.0,
                  "media_op": tr.mean() if len(tr) else 0.0,
                  "profit_factor": gains / losses if losses > 0 else np.inf})
    if position is not None:
        m["esposizione"] = position.mean()
    return m
