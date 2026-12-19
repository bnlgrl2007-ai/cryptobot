import numpy as np
import pandas as pd

from cryptobot.strategy import StrategyParams, compute, decide


def test_no_lookahead(market_data):
    """La decisione all'istante t non deve cambiare se aggiungo dati futuri."""
    closes, dvol, _, btc = market_data
    p = StrategyParams()
    full = compute(closes, dvol, btc, p)
    for t in closes.index[400::97]:
        part = compute(closes.loc[:t], dvol.loc[:t], btc.loc[:t.floor("1D")], p)
        a, b = full["weights"].loc[t], part["weights"].loc[t]
        assert np.allclose(a.values, b.values, atol=1e-12), t


def test_weights_bounds(market_data):
    closes, dvol, _, btc = market_data
    for lvl in ("prudente", "equilibrato", "aggressivo"):
        w = compute(closes, dvol, btc, StrategyParams(risk_level=lvl))["weights"]
        assert (w >= -1e-12).all().all()
        assert (w.sum(axis=1) <= 1 + 1e-9).all()


def test_negative_regime_means_cash(market_data):
    closes, dvol, _, btc = market_data
    falling = btc * np.linspace(1, 0.3, len(btc))      # Bitcoin sempre in calo
    c = compute(closes, dvol, falling, StrategyParams())
    assert c["weights"].iloc[-200:].sum(axis=1).max() == 0


def test_universe_size(market_data):
    closes, dvol, _, btc = market_data
    dec = decide(closes, dvol, btc, StrategyParams(universe_size=5))
    assert len(dec.universe) == 5
    assert set(dec.weights) <= set(dec.universe)
