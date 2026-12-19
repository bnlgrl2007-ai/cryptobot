"""Download dello storico candele da data.binance.vision (archivio pubblico e gratuito di Binance).

Uso:  python -m cryptobot.history BTCUSDT ETHUSDT --start 2021-01 --end 2026-11
Salva un file Parquet per simbolo in data/<SIMBOLO>_1m.parquet (candele da 1 minuto, orari UTC).
"""
from __future__ import annotations

import argparse
import io
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import requests

BASE = "https://data.binance.vision/data/spot/monthly/klines/{s}/1m/{s}-1m-{m}.zip"
DAILY = "https://data.binance.vision/data/spot/daily/klines/{s}/1m/{s}-1m-{d}.zip"
COLS = ["open_time", "open", "high", "low", "close", "volume", "close_time",
        "quote_volume", "trades", "taker_buy_base", "taker_buy_quote", "ignore"]
DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def _fetch(url: str) -> pd.DataFrame | None:
    for _ in range(4):
        try:
            r = requests.get(url, timeout=60)
            if r.status_code == 404:
                return None
            r.raise_for_status()
            with zipfile.ZipFile(io.BytesIO(r.content)) as z:
                raw = z.read(z.namelist()[0])
            df = pd.read_csv(io.BytesIO(raw), header=None, names=COLS)
            if not str(df.iloc[0, 0]).isdigit():  # alcuni file hanno l'intestazione
                df = df.iloc[1:].astype({"open_time": "int64"})
            return df
        except requests.RequestException:
            continue
    raise RuntimeError(f"download fallito: {url}")


def _to_frame(df: pd.DataFrame) -> pd.DataFrame:
    t = df["open_time"].astype("int64")
    # dal 2025 Binance usa i microsecondi invece dei millisecondi
    t = t.where(t < 10**14, t // 1000)
    out = pd.DataFrame({
        "open": df["open"].astype(float), "high": df["high"].astype(float),
        "low": df["low"].astype(float), "close": df["close"].astype(float),
        "volume": df["volume"].astype(float),
    })
    out.index = pd.to_datetime(t.values, unit="ms", utc=True)
    out.index.name = "time"
    return out


def download(symbol: str, start: str, end: str, days_after: list[str] | None = None) -> Path:
    months = [p.strftime("%Y-%m") for p in pd.period_range(start, end, freq="M")]
    urls = [BASE.format(s=symbol, m=m) for m in months]
    urls += [DAILY.format(s=symbol, d=d) for d in (days_after or [])]
    with ThreadPoolExecutor(8) as ex:
        parts = [p for p in ex.map(_fetch, urls) if p is not None]
    if not parts:
        raise RuntimeError(f"nessun dato per {symbol}")
    df = pd.concat([_to_frame(p) for p in parts]).sort_index()
    df = df[~df.index.duplicated()]
    DATA_DIR.mkdir(exist_ok=True)
    path = DATA_DIR / f"{symbol}_1m.parquet"
    df.to_parquet(path, compression="zstd")
    return path


def load(symbol: str, timeframe: str = "1min", start: str | None = None, end: str | None = None) -> pd.DataFrame:
    """Carica lo storico e lo ricampiona al timeframe richiesto (es. '15min', '1h')."""
    df = pd.read_parquet(DATA_DIR / f"{symbol}_1m.parquet")
    if start:
        df = df[df.index >= pd.Timestamp(start, tz="UTC")]
    if end:
        df = df[df.index < pd.Timestamp(end, tz="UTC")]
    if timeframe in ("1min", "1m"):
        return df
    return resample(df, timeframe)


def resample(df: pd.DataFrame, timeframe: str) -> pd.DataFrame:
    agg = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    return df.resample(timeframe, label="left", closed="left").agg(agg).dropna()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("symbols", nargs="+")
    ap.add_argument("--start", default="2021-01")
    ap.add_argument("--end", default="2026-11")
    ap.add_argument("--days", default="", help="giorni extra dopo l'ultimo mese, es. 2026-12-01:2026-12-18")
    a = ap.parse_args()
    days = []
    if a.days:
        d0, d1 = a.days.split(":")
        days = [d.strftime("%Y-%m-%d") for d in pd.date_range(d0, d1)]
    for s in a.symbols:
        p = download(s, a.start, a.end, days)
        print(f"{s}: {p} ({len(pd.read_parquet(p)):,} candele)", flush=True)
