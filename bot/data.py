"""Chargement des cours (Yahoo Finance, cours ajustés des dividendes)."""
import json
from pathlib import Path

import pandas as pd
import requests

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
URL = "https://query1.finance.yahoo.com/v8/finance/chart/{t}?period1=0&period2=9999999999&interval=1d"


def download(ticker: str) -> None:
    r = requests.get(URL.format(t=ticker), headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
    r.raise_for_status()
    DATA_DIR.mkdir(exist_ok=True)
    (DATA_DIR / f"{ticker}.json").write_text(r.text)


def load(ticker: str, refresh: bool = False) -> pd.Series:
    path = DATA_DIR / f"{ticker}.json"
    if refresh or not path.exists():
        download(ticker)
    res = json.loads(path.read_text())["chart"]["result"][0]
    idx = pd.to_datetime(res["timestamp"], unit="s").normalize()
    s = pd.Series(res["indicators"]["adjclose"][0]["adjclose"], index=idx, name=ticker, dtype=float)
    return s[~s.index.duplicated(keep="last")].dropna()


def load_many(tickers, refresh: bool = False) -> pd.DataFrame:
    df = pd.concat([load(t, refresh) for t in tickers], axis=1).sort_index()
    return df.ffill().dropna()
