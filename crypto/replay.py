"""Rejoue le VRAI moteur du bot (crypto/engine.py) sur un historique de bougies.

Sert à vérifier que le bot temps réel prend les mêmes décisions que le backtest.
    python -m crypto.replay --csv data/binance_BTCUSDT_1h.csv
"""
from __future__ import annotations

import argparse

import pandas as pd

from .backtest import RiskConfig
from .broker import ReplayBroker
from .config import BotConfig
from .engine import Engine
from .storage import Store
from .strategy import StrategyConfig


def replay(df: pd.DataFrame, strat: StrategyConfig, risk: RiskConfig, timeframe: str = "4h",
           start: int = 201, window: int = 720) -> list[dict]:
    cfg = BotConfig(capital=risk.capital, timeframe=timeframe, strategy=strat, risk=risk, max_drawdown=0.99)
    broker = ReplayBroker(df, timeframe, risk.capital, risk.taker_fee, risk.slippage)
    store = Store(":memory:")
    eng = Engine(cfg, broker, store)
    for i in range(start, len(df)):
        broker.begin_bar(i)
        eng.on_tick()
        eng.on_candles(broker.candles(window))
    return store.closed_trades()


def main() -> None:
    from .backtest import run
    from .data import load_csv, resample

    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True)
    a = ap.parse_args()
    df = resample(load_csv(a.csv), "4h")
    strat, risk = StrategyConfig(tp_atr=None, trail_atr=3.0), RiskConfig()
    bot = pd.DataFrame(replay(df, strat, risk))
    bt = pd.DataFrame([t.__dict__ for t in run(df, strat, risk, start=df.index[201]).trades])
    print(f"bot : {len(bot)} trades, P&L {bot.pnl.sum():.2f} | backtest : {len(bt)} trades, P&L {bt.pnl.sum():.2f}")
    m = pd.merge(bot.assign(t=pd.to_datetime(bot.entry_time)), bt.assign(t=bt.entry_time), on="t", how="outer",
                 suffixes=("_bot", "_bt"), indicator=True)
    print(m["_merge"].value_counts())
    print(m[["t", "reason_bot", "reason_bt", "pnl_bot", "pnl_bt"]].to_string())


if __name__ == "__main__":
    main()
