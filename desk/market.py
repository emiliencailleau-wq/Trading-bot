"""Indicateurs partagés par le backtest et le bot réel (mêmes fonctions = mêmes décisions).

Tout est calculé sur bougies CLÔTURÉES. La tendance 4 h est reconstruite à partir des bougies 1 h ;
une bougie 4 h n'est utilisée qu'une fois entièrement close.
"""
from __future__ import annotations

import pandas as pd

from crypto.strategy import atr, ema

from .config import StrategyParams

OHLCV = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}


def trend_4h(df: pd.DataFrame) -> pd.DataFrame:
    x = df.resample("4h").agg(OHLCV).dropna()
    f = pd.DataFrame(index=x.index)
    e20, e50, e200 = ema(x["close"], 20), ema(x["close"], 50), ema(x["close"], 200)
    f["trend_up"] = (e20 > e50) & (x["close"] > e200)
    f["trend_down"] = e20 < e50
    f["ema200_4h"] = e200
    # la bougie 4 h qui démarre à T est close à T+4h : connue pour les bougies 1 h ouvertes à partir de T+3h
    f.index = f.index + pd.Timedelta("3h")
    return f


def signals(df: pd.DataFrame, p: StrategyParams) -> pd.DataFrame:
    d = df.copy()
    d["atr"] = atr(d, 14)
    d["ema200"] = ema(d["close"], p.ema_trend_1h)
    d["highest"] = d["high"].rolling(p.breakout_bars).max().shift()
    d["vol_ratio"] = d["volume"] / d["volume"].rolling(50).mean()
    d["breakout"] = (d["close"] > d["highest"]) & (d["vol_ratio"] > p.volume_ratio) & (d["close"] > d["ema200"])
    t = trend_4h(df).reindex(d.index, method="ffill")
    d["trend_up"] = t["trend_up"].fillna(False).astype(bool)
    d["trend_down"] = t["trend_down"].fillna(False).astype(bool)
    d["ema200_4h"] = t["ema200_4h"]
    return d


def min_history(p: StrategyParams) -> int:
    return 4 * 200 + 20  # 200 bougies 4 h pour l'EMA 200
