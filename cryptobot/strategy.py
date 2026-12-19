"""Strategia del bot: "Rotazione Momentum" con filtro di mercato e controllo della volatilità.

Idea in parole semplici
-----------------------
1. Tra le cripto più scambiate del momento (le 10 con più volume negli ultimi 30 giorni) si
   guarda quali sono salite di più nelle ultime settimane (momentum).
2. Si investe nelle 2-3 più forti, ma solo se stanno davvero salendo e solo se Bitcoin,
   che guida tutto il mercato, è in tendenza positiva (sopra la sua media mobile).
   Se il mercato è negativo il bot resta liquido (in dollari digitali, USDT/USDC).
3. Per non dipendere da una sola scelta di parametri, il bot fa la media di 16 varianti
   (4 periodi di momentum x 2 numeri di cripto x 2 filtri di mercato): è più stabile.
4. Freno di volatilità: quando il mercato diventa molto agitato il bot investe una parte
   minore del capitale, così le perdite nei momenti peggiori sono più contenute.
5. Il capitale è diviso in 6 "fette": ogni 4 ore il bot ribilancia una fetta. Così lavora tutto
   il giorno e il risultato non dipende dalla fortuna di aver scelto un certo orario.

Questo modulo è usato IDENTICO sia nei test storici sia dal bot dal vivo.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

RISK_LEVELS = {
    # obiettivo di volatilità annua del portafoglio
    "prudente": 0.30,
    "equilibrato": 0.40,
    "aggressivo": 0.60,
}


@dataclass
class StrategyParams:
    lookbacks_days: tuple = (7, 14, 30, 60)
    top_k: tuple = (2, 3)
    regime_days: tuple = (50, 100)
    universe_size: int = 10          # le N cripto più liquide tra cui scegliere
    liquidity_days: int = 30
    bars_per_day: int = 6            # candele da 4 ore
    tranches: int = 6                # capitale diviso in 6 parti, una ribilanciata ogni 4 ore
    risk_level: str = "equilibrato"
    vol_window_days: int = 20
    cost_estimate: float = 0.0013    # per lato, usato solo per stimare la volatilità

    @property
    def vol_target(self) -> float:
        return RISK_LEVELS[self.risk_level]

    @property
    def warmup_days(self) -> int:
        return max(max(self.lookbacks_days), self.liquidity_days, self.vol_window_days) + 45


@dataclass
class Decision:
    """Risultato della strategia in un certo istante, con tutto ciò che serve per spiegarlo."""
    time: pd.Timestamp
    weights: dict                    # peso finale per cripto (0-1), somma <= 1
    raw_weights: dict                # pesi prima del freno di volatilità
    scale: float                     # frazione del capitale investibile (freno di volatilità)
    regime: dict                     # {giorni: True/False} Bitcoin sopra la media
    universe: list                   # cripto ammesse (più liquide)
    momentum: pd.DataFrame           # rendimento per periodo (righe: cripto, colonne: giorni)
    realized_vol: float
    details: dict = field(default_factory=dict)


def btc_regime_daily(btc_daily_close: pd.Series, days: int) -> pd.Series:
    """True dal giorno D+1 se il giorno D Bitcoin ha chiuso sopra la media mobile di `days` giorni."""
    ma = btc_daily_close.rolling(days, min_periods=days).mean()
    return (btc_daily_close > ma).shift(1, fill_value=False)


def _tranche_masks(index: pd.DatetimeIndex, tranches: int, bars_per_day: int) -> list:
    """Una maschera per ogni 'fetta' di capitale: la fetta j decide alle candele delle ore j*(24/tranches)."""
    step = bars_per_day // tranches if tranches <= bars_per_day else 1
    hours = [(j * step * (24 // bars_per_day)) % 24 for j in range(tranches)]
    return [pd.Series(np.asarray(index.hour == h), index=index) for h in hours]


def _hold_between(w: pd.DataFrame, mask: pd.Series) -> pd.DataFrame:
    return w.where(mask, np.nan).ffill().fillna(0.0)


def compute(closes: pd.DataFrame, dvol: pd.DataFrame, btc_daily_close: pd.Series,
            p: StrategyParams) -> dict:
    """Calcolo vettoriale su tutta la storia disponibile.

    closes, dvol: candele da 4 ore (righe: orario di apertura UTC, colonne: cripto), NaN se non quotata.
    Ritorna pesi finali decisi a ogni candela (validi dalla candela successiva) e serie di supporto.
    """
    bd = p.bars_per_day
    idx = closes.index
    rets = closes.pct_change(fill_method=None).fillna(0.0)
    liq = dvol.rolling(p.liquidity_days * bd, min_periods=10 * bd).mean()
    liq_rank = liq.rank(axis=1, ascending=False)
    exists = closes.notna()
    in_universe = (liq_rank <= p.universe_size) & exists
    masks = _tranche_masks(idx, p.tranches, bd)

    regimes = {}
    for rd in p.regime_days:
        r = btc_regime_daily(btc_daily_close, rd)
        regimes[rd] = r.reindex(idx, method="ffill").fillna(False).astype(bool)

    moms = {lb: closes.pct_change(lb * bd, fill_method=None) for lb in p.lookbacks_days}
    n_cfg = 0
    raw = pd.DataFrame(0.0, index=idx, columns=closes.columns)
    for lb, mom in moms.items():
        m = mom.where(in_universe)
        rank = m.rank(axis=1, ascending=False)
        for k in p.top_k:
            pick = (m > 0) & (rank <= k)
            for rd, reg in regimes.items():
                w = pick & reg.values[:, None]
                raw += w.astype(float) / k
                n_cfg += 1
    raw /= n_cfg
    # ogni fetta aggiorna i suoi pesi solo alla sua ora; il portafoglio è la media delle fette
    sig = raw
    raw = sum(_hold_between(sig, m) for m in masks) / len(masks)
    raw = raw.where(exists, 0.0)

    # rendimento giornaliero (stimato) del portafoglio non frenato -> volatilità realizzata
    w_exec = raw.shift(1).fillna(0.0)
    gross = (w_exec * rets).sum(axis=1)
    turn = w_exec.diff().abs().sum(axis=1).fillna(0.0)
    unscaled = gross - turn * p.cost_estimate
    daily = (1 + unscaled).resample("1D").prod() - 1
    vol = daily.rolling(p.vol_window_days, min_periods=5).std() * np.sqrt(365)
    scale_d = (p.vol_target / vol).clip(upper=1.0).where(vol > 0, 1.0).shift(1).fillna(1.0)
    vol_prev = vol.shift(1)
    scale = scale_d.reindex(idx, method="ffill").fillna(1.0)
    final = sum(_hold_between(sig.mul(scale, axis=0), m) for m in masks) / len(masks)
    final = final.where(exists, 0.0)
    return {"weights": final, "raw": raw, "scale": scale, "regimes": regimes, "moms": moms,
            "in_universe": in_universe, "liq": liq, "vol": vol_prev.reindex(idx, method="ffill"),
            "unscaled_daily": daily, "signal": sig}


def decide(closes, dvol, btc_daily_close, p: StrategyParams, at: pd.Timestamp | None = None) -> Decision:
    """Decisione alla candela `at` (default: ultima candela chiusa disponibile)."""
    c = compute(closes, dvol, btc_daily_close, p)
    return decision_at(c, at if at is not None else closes.index[-1], p)


def decision_at(c: dict, t: pd.Timestamp, p: StrategyParams) -> Decision:
    w = c["weights"].loc[t]
    rw = c["raw"].loc[t]
    uni = [s for s, ok in c["in_universe"].loc[t].items() if ok]
    mom = pd.DataFrame({lb: m.loc[t] for lb, m in c["moms"].items()}).reindex(uni)
    sort_col = 14 if 14 in mom.columns else mom.columns[0]
    mom = mom.sort_values(sort_col, ascending=False)
    vol = c["vol"].loc[t]
    return Decision(time=t, weights={s: float(v) for s, v in w.items() if v > 1e-6},
                    raw_weights={s: float(v) for s, v in rw.items() if v > 1e-6},
                    scale=float(c["scale"].loc[t]),
                    regime={rd: bool(r.loc[t]) for rd, r in c["regimes"].items()},
                    universe=uni, momentum=mom,
                    realized_vol=float(vol) if pd.notna(vol) else float("nan"))


def is_decision_bar(bar_open: pd.Timestamp, p: StrategyParams) -> bool:
    step_h = 24 // p.tranches
    return bar_open.hour % step_h == 0
