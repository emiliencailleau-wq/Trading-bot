"""Backtest de la salle complète (les vrais agents, bougie par bougie) sur plusieurs paires.

    python -m desk.backtest                      # BTC, ETH, SOL 1 h, 2021 -> aujourd'hui, frais OKX
    python -m desk.backtest --fee 0.001          # autre niveau de frais
    python -m desk.backtest --start 2024-01-01   # période de test seulement

Données : data/binance_<SYM>_15m.csv (python -m crypto.binance_vision --symbol BTCUSDT --interval 15m --since 2021-01 --mirror).
L'Analyste actus est neutre ici : on n'a pas d'archive d'actualités datées pour 2021-2026.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from .broker import ReplayDesk
from .config import DeskConfig
from .journal import Journal
from .market import min_history, signals
from .room import TradingRoom
from .store import Store

ROOT = Path(__file__).resolve().parents[1]


def load(sym: str) -> pd.DataFrame:
    df = pd.read_csv(ROOT / "data" / f"binance_{sym}_15m.csv")
    df.index = pd.to_datetime(df.pop("timestamp"), unit="ms", utc=True)
    return df.astype(float).resample("1h").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}).dropna()


def run(cfg: DeskConfig, symbols=("BTCUSDT", "ETHUSDT", "SOLUSDT"), start: str | None = None,
        end: str | None = None, verbose: bool = False) -> dict:
    raw = {s: load(s) for s in symbols}
    idx = sorted(set.intersection(*(set(d.index) for d in raw.values())))
    idx = pd.DatetimeIndex(idx)
    sig = {s: signals(d.reindex(idx).ffill(), cfg.strategy) for s, d in raw.items()}
    warm = min_history(cfg.strategy)
    lo = max(warm, idx.searchsorted(pd.Timestamp(start, tz="UTC")) if start else warm)
    hi = idx.searchsorted(pd.Timestamp(end, tz="UTC")) if end else len(idx)
    names = {s: s.replace("USDT", "/USDC") for s in symbols}
    frames = {names[s]: d for s, d in sig.items()}
    broker = ReplayDesk(frames, cfg.risk.capital, cfg.risk.taker_fee, cfg.risk.slippage)
    store = Store(":memory:")
    journal = Journal(store=None, quiet=not verbose)
    room = TradingRoom(cfg, broker, store, journal)
    rows = {s: list(d.itertuples(index=False)) for s, d in frames.items()}
    cols = {s: list(d.columns) for s, d in frames.items()}
    curve = []
    for i in range(lo, hi):
        broker.begin_bar(i)  # stops touchés pendant la bougie
        room.on_tick()
        bar_ms = int(idx[i].value // 10**6)
        for s in frames:
            room.on_bar(s, pd.Series(rows[s][i], index=cols[s]), bar_ms)
        curve.append((idx[i], room.equity()))
    eq = pd.Series(dict(curve))
    trades = pd.DataFrame(store.closed_trades())
    return {"equity": eq, "trades": trades, "store": store, "journal": journal}


def summary(res: dict, capital: float) -> dict:
    eq, t = res["equity"], res["trades"]
    yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    dd = (eq / eq.cummax() - 1).min()
    rets = eq.resample("1D").last().pct_change().dropna()
    out = {"début": str(eq.index[0].date()), "fin": str(eq.index[-1].date()), "capital_final": round(eq.iloc[-1], 2),
           "an_%": round(100 * ((eq.iloc[-1] / capital) ** (1 / yrs) - 1), 1), "dd_max_%": round(100 * dd, 1),
           "sharpe": round(rets.mean() / rets.std() * np.sqrt(365), 2) if rets.std() else 0,
           "trades": len(t), "trades_par_mois": round(len(t) / yrs / 12, 1)}
    if len(t):
        out |= {"gagnants_%": round(100 * (t.pnl > 0).mean(), 1),
                "gain_moyen_R": round(t.r_multiple.mean(), 2),
                "frais_payés": round(t.fees.sum(), 2),
                "profit_factor": round(t.loc[t.pnl > 0, "pnl"].sum() / -t.loc[t.pnl <= 0, "pnl"].sum(), 2)}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fee", type=float, default=None)
    ap.add_argument("--start")
    ap.add_argument("--end")
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args()
    cfg = DeskConfig()
    if a.fee is not None:
        cfg.risk.taker_fee = a.fee
    res = run(cfg, start=a.start, end=a.end, verbose=a.verbose)
    for k, v in summary(res, cfg.risk.capital).items():
        print(f"{k:>16} : {v}")


if __name__ == "__main__":
    main()
