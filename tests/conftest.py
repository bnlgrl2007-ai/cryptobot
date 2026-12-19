import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cryptobot.config import Config  # noqa: E402


def make_market_data(days=320, coins=12, seed=7, crash_at=None):
    """Prezzi sintetici da 4 ore: BTC in trend positivo a fasi, altre cripto correlate con propri trend."""
    rng = np.random.default_rng(seed)
    n = days * 6
    idx = pd.date_range("2025-01-01", periods=n, freq="4h", tz="UTC")
    phase = np.where((np.arange(n) // (60 * 6)) % 2 == 0, 0.0008, -0.0006)
    btc_r = phase + rng.normal(0, 0.008, n)
    if crash_at is not None:
        btc_r[crash_at:crash_at + 12] = -0.06
    names = ["BTC"] + [f"C{i}" for i in range(1, coins)]
    closes, vols = {}, {}
    for i, nm in enumerate(names):
        r = btc_r if i == 0 else 1.2 * btc_r + rng.normal(0.0002 * (i % 4 - 1), 0.012, n)
        closes[nm] = 100 * (i + 1) * np.exp(np.cumsum(r))
        vols[nm] = rng.uniform(1e3, 5e3, n) * (coins - i)
    closes = pd.DataFrame(closes, index=idx)
    opens = closes.shift(1).fillna(closes.iloc[0])
    dvol = closes * pd.DataFrame(vols, index=idx)
    btc_daily = closes["BTC"].resample("1D").last()
    return closes, dvol, opens, btc_daily


@pytest.fixture
def market_data():
    return make_market_data()


@pytest.fixture
def cfg(tmp_path):
    return Config(db_path=str(tmp_path / "t.db"), data_dir=str(tmp_path), log_path=str(tmp_path / "t.log"),
                  initial_capital=100.0)
