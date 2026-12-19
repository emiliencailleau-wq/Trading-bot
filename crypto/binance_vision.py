"""Historique complet de bougies depuis les archives publiques de Binance (data.binance.vision).

    python -m crypto.binance_vision --symbol BTCUSDT --since 2017-08 --out data/binance_BTCUSDT_1h.csv

Plus rapide que l'API (un zip par mois). Les mois en cours sont complétés avec les
archives quotidiennes. Le CSV produit a le même format que crypto/fetch_ccxt.py.
Remarque : BTC/USDC a des trous en 2022-2023 sur Binance (retrait temporaire de la paire),
d'où l'usage de BTC/USDT, au prix quasi identique, pour les tests longs.
"""
import argparse
import io
import zipfile
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests

BASE = "https://data.binance.vision/data/spot"
# miroir S3 officiel du même bucket (utile si data.binance.vision est filtré)
S3 = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision/data/spot"
COLS = ["timestamp", "open", "high", "low", "close", "volume"]


def _get_zip(url: str, cache: Path) -> pd.DataFrame | None:
    if not cache.exists():
        r = requests.get(url, timeout=60)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(r.content)
    with zipfile.ZipFile(cache) as z:
        raw = z.read(z.namelist()[0])
    df = pd.read_csv(io.BytesIO(raw), header=None, usecols=range(6), names=COLS)
    if not str(df.iloc[0, 0]).isdigit():  # certaines archives ont un en-tête
        df = df.iloc[1:].astype(float)
    ts = df["timestamp"].astype("int64")
    df["timestamp"] = ts.where(ts < 10**14, ts // 1000)  # µs -> ms (archives depuis 2025)
    return df


def download(symbol: str, interval: str, since: str, base: str, cache_dir: Path) -> pd.DataFrame:
    parts = []
    month = pd.Period(since, "M")
    this_month = pd.Period(date.today(), "M")
    while month < this_month:
        f = f"{symbol}-{interval}-{month}.zip"
        df = _get_zip(f"{base}/monthly/klines/{symbol}/{interval}/{f}", cache_dir / f)
        if df is None and month == this_month - 1:  # mois précédent pas encore archivé
            break
        if df is not None:
            parts.append(df)
        month += 1
    last = pd.to_datetime(parts[-1]["timestamp"].iloc[-1], unit="ms").date() if parts else pd.Timestamp(since).date()
    d = last + timedelta(days=1)
    while d < date.today():
        f = f"{symbol}-{interval}-{d}.zip"
        df = _get_zip(f"{base}/daily/klines/{symbol}/{interval}/{f}", cache_dir / "daily" / f)
        if df is not None:
            parts.append(df)
        d += timedelta(days=1)
    out = pd.concat(parts).drop_duplicates("timestamp").sort_values("timestamp")
    return out.reset_index(drop=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="BTCUSDT")
    ap.add_argument("--interval", default="1h")
    ap.add_argument("--since", default="2017-08")
    ap.add_argument("--mirror", action="store_true", help="utiliser le miroir S3")
    ap.add_argument("--out")
    a = ap.parse_args()
    root = Path(__file__).resolve().parent.parent / "data"
    df = download(a.symbol, a.interval, a.since, S3 if a.mirror else BASE, root / "binance_cache" / a.symbol)
    out = Path(a.out) if a.out else root / f"binance_{a.symbol}_{a.interval}.csv"
    df.to_csv(out, index=False)
    print(f"{len(df)} bougies {a.symbol} {a.interval} -> {out}")


if __name__ == "__main__":
    main()
