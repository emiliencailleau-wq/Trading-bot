"""Moteur de backtest bougie par bougie, une seule position long à la fois.

Hypothèses d'exécution (conservatrices) :
- signal lu à la clôture de la bougie i, ordre au marché à l'ouverture de i+1
  (frais taker + slippage) ;
- Stop-Loss = ordre stop-market : exécuté au niveau du stop moins le slippage, ou à
  l'ouverture si le cours ouvre déjà sous le stop (frais taker) ;
- Take-Profit = ordre limite posé dans le carnet : exécuté au prix TP (frais maker) ;
- si une même bougie touche le SL et le TP, on suppose que le SL est touché en premier ;
- sortie de tendance : constatée à la clôture, exécutée à l'ouverture suivante (taker).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from pydantic import BaseModel

from .strategy import StrategyConfig, indicators


class RiskConfig(BaseModel):
    capital: float = 500.0
    risk_per_trade: float = 0.01
    max_cash_fraction: float = 0.95
    maker_fee: float = 0.0010
    taker_fee: float = 0.0026
    slippage: float = 0.0005


@dataclass
class Trade:
    entry_time: pd.Timestamp
    entry_price: float
    qty: float
    stop: float
    target: float
    exit_time: pd.Timestamp | None = None
    exit_price: float | None = None
    reason: str = ""
    initial_stop: float = 0.0
    fees: float = 0.0
    pnl: float = 0.0
    r_multiple: float = 0.0


@dataclass
class Result:
    equity: pd.Series
    trades: list[Trade] = field(default_factory=list)
    data: pd.DataFrame | None = None


def run(df: pd.DataFrame, strat: StrategyConfig | None = None, risk: RiskConfig | None = None,
        start: pd.Timestamp | None = None) -> Result:
    strat, risk = strat or StrategyConfig(), risk or RiskConfig()
    d = indicators(df, strat)
    # on ne trade qu'une fois tous les indicateurs « chauds » (EMA 200 comprise)
    warm = d["ema_trend"].first_valid_index()
    first = max(d.index.get_loc(warm) + 1, d.index.get_loc(start) if start is not None else 0)

    o, h, l, c = (d[k].to_numpy() for k in ("open", "high", "low", "close"))
    atr_ = d["atr"].to_numpy()
    sig, texit = d["entry_signal"].to_numpy(), d["trend_exit"].to_numpy()
    idx = d.index

    cash, qty = risk.capital, 0.0
    pos: Trade | None = None
    trades: list[Trade] = []
    pending_entry = pending_exit = False
    allow_from = 0
    equity = np.full(len(d), np.nan)

    def close_pos(i: int, price: float, fee_rate: float, reason: str) -> None:
        nonlocal cash, qty, pos
        gross = qty * price
        fee = gross * fee_rate
        cash += gross - fee
        pos.exit_time, pos.exit_price, pos.reason = idx[i], price, reason
        pos.fees += fee
        pos.pnl = gross - fee - pos.qty * pos.entry_price - (pos.fees - fee)
        risk_cash = pos.qty * (pos.entry_price - pos.initial_stop)
        pos.r_multiple = pos.pnl / risk_cash if risk_cash > 0 else 0.0
        trades.append(pos)
        qty, pos = 0.0, None

    for i in range(first, len(d)):
        # 1) ordres décidés à la clôture précédente, exécutés à l'ouverture
        if pending_exit and pos is not None:
            close_pos(i, o[i] * (1 - risk.slippage), risk.taker_fee, "tendance")
        pending_exit = False
        if pending_entry and pos is None:
            fill = o[i] * (1 + risk.slippage)
            stop = fill - strat.sl_atr * atr_[i - 1]
            target = fill + strat.tp_atr * atr_[i - 1] if strat.tp_atr else np.inf
            if stop > 0 and fill > stop:
                q_risk = cash * risk.risk_per_trade / (fill - stop)
                q_cap = risk.max_cash_fraction * cash / fill
                q = min(q_risk, q_cap)
                fee = q * fill * risk.taker_fee
                cash -= q * fill + fee
                qty = q
                pos = Trade(idx[i], fill, q, stop, target, initial_stop=stop, fees=fee)
        pending_entry = False

        # 2) SL / TP pendant la bougie
        if pos is not None:
            if o[i] <= pos.stop:
                close_pos(i, o[i] * (1 - risk.slippage), risk.taker_fee, "stop")
                allow_from = i + strat.cooldown_bars
            elif l[i] <= pos.stop:
                close_pos(i, pos.stop * (1 - risk.slippage), risk.taker_fee, "stop")
                allow_from = i + strat.cooldown_bars
            elif o[i] >= pos.target or h[i] >= pos.target:
                close_pos(i, max(pos.target, o[i]), risk.maker_fee, "objectif")

        # 3) décisions à la clôture
        if pos is not None and strat.trail_atr:
            pos.stop = max(pos.stop, c[i] - strat.trail_atr * atr_[i])
        if pos is not None and texit[i]:
            pending_exit = True
        elif pos is None and sig[i] and i >= allow_from:
            pending_entry = True

        equity[i] = cash + qty * c[i]

    if pos is not None:  # position encore ouverte : valorisée au dernier cours
        pos.reason = "ouverte"
    eq = pd.Series(equity, index=idx).dropna()
    res = Result(eq, trades, d)
    res.open_trade = pos
    return res


def stats(res: Result, df: pd.DataFrame, bars_per_year: float) -> dict:
    eq = res.equity
    t = res.trades
    years = len(eq) / bars_per_year
    total = eq.iloc[-1] / eq.iloc[0] - 1
    dd = (eq / eq.cummax() - 1).min()
    pnl = np.array([x.pnl for x in t])
    wins, losses = pnl[pnl > 0], pnl[pnl <= 0]
    rets = eq.pct_change().dropna()
    sharpe = rets.mean() / rets.std() * np.sqrt(bars_per_year) if rets.std() > 0 else np.nan
    bh = df["close"].reindex(eq.index)
    in_pos = sum((x.exit_time - x.entry_time).total_seconds() for x in t)
    if getattr(res, "open_trade", None) is not None:
        in_pos += (eq.index[-1] - res.open_trade.entry_time).total_seconds()
    return {
        "capital_final": eq.iloc[-1],
        "perf_totale_%": 100 * total,
        "perf_annuelle_%": 100 * ((1 + total) ** (1 / years) - 1),
        "pire_baisse_%": 100 * dd,
        "sharpe": sharpe,
        "nb_trades": len(t),
        "taux_gain_%": 100 * len(wins) / len(t) if t else np.nan,
        "profit_factor": wins.sum() / -losses.sum() if len(losses) and losses.sum() < 0 else np.nan,
        "R_moyen": np.mean([x.r_multiple for x in t]) if t else np.nan,
        "frais_payes": sum(x.fees for x in t),
        "temps_investi_%": 100 * in_pos / (eq.index[-1] - eq.index[0]).total_seconds(),
        "sorties_stop": sum(x.reason == "stop" for x in t),
        "sorties_objectif": sum(x.reason == "objectif" for x in t),
        "sorties_tendance": sum(x.reason == "tendance" for x in t),
        "buy_hold_%": 100 * (bh.iloc[-1] / bh.iloc[0] - 1),
        "buy_hold_pire_baisse_%": 100 * (bh / bh.cummax() - 1).min(),
    }
