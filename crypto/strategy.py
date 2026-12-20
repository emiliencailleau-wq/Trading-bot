"""Stratégie V1 : Trend Following Long-Only BTC/USDC.

Tout est calculé sur bougies CLÔTURÉES : la ligne i d'un DataFrame d'indicateurs
n'utilise que les bougies 0..i. Le signal lu sur la bougie i (= t-1) est exécuté
à l'ouverture de la bougie i+1 (= t).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from typing import Literal

from pydantic import BaseModel


class StrategyConfig(BaseModel):
    ema_fast: int = 20
    ema_slow: int = 50
    ema_trend: int = 200
    rsi_len: int = 14
    adx_len: int = 14
    atr_len: int = 14
    adx_min: float = 20.0
    rsi_max: float = 70.0
    sl_atr: float = 2.0
    tp_atr: float | None = 4.0      # None = pas d'objectif, on laisse courir
    trail_atr: float | None = None  # stop suiveur : plus haut des clôtures - k * ATR
    cooldown_bars: int = 2
    entry_mode: Literal["cross", "state"] = "cross"  # state = EMA rapide > lente, sans exiger un croisement frais


def _rma(s: pd.Series, n: int) -> pd.Series:
    """Moyenne lissée de Wilder (RMA), utilisée par RSI, ATR et ADX."""
    return s.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    d = close.diff()
    up, down = _rma(d.clip(lower=0), n), _rma(-d.clip(upper=0), n)
    return 100 - 100 / (1 + up / down.replace(0, np.nan))


def true_range(df: pd.DataFrame) -> pd.Series:
    pc = df["close"].shift()
    return pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1).max(axis=1)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    return _rma(true_range(df), n)


def adx(df: pd.DataFrame, n: int = 14) -> pd.Series:
    up = df["high"].diff()
    down = -df["low"].diff()
    plus_dm = pd.Series(np.where((up > down) & (up > 0), up, 0.0), index=df.index)
    minus_dm = pd.Series(np.where((down > up) & (down > 0), down, 0.0), index=df.index)
    tr = _rma(true_range(df), n)
    plus_di = 100 * _rma(plus_dm, n) / tr
    minus_di = 100 * _rma(minus_dm, n) / tr
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    return _rma(dx, n)


def indicators(df: pd.DataFrame, cfg: StrategyConfig) -> pd.DataFrame:
    out = df.copy()
    out["ema_fast"] = ema(df["close"], cfg.ema_fast)
    out["ema_slow"] = ema(df["close"], cfg.ema_slow)
    out["ema_trend"] = ema(df["close"], cfg.ema_trend)
    out["rsi"] = rsi(df["close"], cfg.rsi_len)
    out["adx"] = adx(df, cfg.adx_len)
    out["atr"] = atr(df, cfg.atr_len)
    prev_fast, prev_slow = out["ema_fast"].shift(), out["ema_slow"].shift()
    cross_up = (prev_fast <= prev_slow) & (out["ema_fast"] > out["ema_slow"])
    trigger = cross_up if cfg.entry_mode == "cross" else (out["ema_fast"] > out["ema_slow"])
    out["entry_signal"] = (
        trigger
        & (out["close"] > out["ema_trend"])
        & (out["adx"] > cfg.adx_min)
        & (out["rsi"] < cfg.rsi_max)
    )
    out["trend_exit"] = out["ema_fast"] < out["ema_slow"]
    return out
