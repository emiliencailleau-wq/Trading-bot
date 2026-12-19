"""Bougies BTC horaires (Yahoo Finance BTC-USD, proxy de BTC/USDC).

Yahoo ne fournit l'horaire que sur ~730 jours. En production le bot utilisera ccxt
(Kraken / Binance Testnet) ; ici on n'a besoin que d'OHLC propres pour le backtest.
"""
import json
from pathlib import Path

import pandas as pd
import requests

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
URL = "https://query1.finance.yahoo.com/v8/finance/chart/{t}?interval=1h&range=730d"


def load_1h(ticker: str = "BTC-USD", refresh: bool = False) -> pd.DataFrame:
    path = DATA_DIR / f"{ticker}_1h.json"
    if refresh or not path.exists():
        r = requests.get(URL.format(t=ticker), headers={"User-Agent": "Mozilla/5.0"}, timeout=60)
        r.raise_for_status()
        DATA_DIR.mkdir(exist_ok=True)
        path.write_text(r.text)
    res = json.loads(path.read_text())["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    df = pd.DataFrame(
        {k: q[k] for k in ("open", "high", "low", "close", "volume")},
        index=pd.to_datetime(res["timestamp"], unit="s", utc=True),
        dtype=float,
    )
    df = df[~df.index.duplicated(keep="last")].dropna(subset=["open", "high", "low", "close"])
    df.index = df.index.floor("h")
    df = df[~df.index.duplicated(keep="last")]
    return df.iloc[:-1]  # la dernière bougie est encore en cours : on l'écarte


def resample(df: pd.DataFrame, tf: str) -> pd.DataFrame:
    """Agrège en 4h (bougies alignées sur 00h/04h/08h... UTC comme les exchanges)."""
    if tf == "1h":
        return df
    rule = tf
    out = df.resample(rule, label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    )
    n = df["close"].resample(rule, label="left", closed="left").count()
    hours = int(tf[:-1])
    out = out[n == hours]  # on ne garde que les bougies complètes
    return out.dropna()


def load_csv(path: str) -> pd.DataFrame:
    """Lit un CSV produit par crypto/fetch_ccxt.py (timestamp en ms, UTC)."""
    df = pd.read_csv(path)
    df.index = pd.to_datetime(df.pop("timestamp"), unit="ms", utc=True)
    return df.astype(float)
