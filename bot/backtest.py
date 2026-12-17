"""Backtest avec frais IBKR Tiered (0,05 %, min 1,25 par ordre), parts entières
ou fractionnaires, et coupe-circuit sur la perte maximale."""
from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class Result:
    equity: pd.Series
    trades: int
    fees: float
    stopped_on: pd.Timestamp | None


def run(prices: pd.DataFrame, weights: pd.DataFrame, capital: float, fee_rate: float = 0.0005,
        fee_min: float = 1.25, max_loss: float = 0.25, min_trade: float = 0.0,
        whole_shares: bool = False, single_line: bool = False,
        min_trade_frac: float = 0.0) -> Result:
    """single_line : on ne passe d'ordre que si l'actif choisi change (stratégie 1 ligne)."""
    prices = prices.loc[weights.index[0]:]
    shares = pd.Series(0.0, index=prices.columns)
    cash = capital
    eq, trades, fees, stopped = [], 0, 0.0, None
    rebal = set(weights.index)
    for d, px in prices.iterrows():
        value = cash + float((shares * px).sum())
        if stopped is None and value <= capital * (1 - max_loss):
            stopped = d  # coupe-circuit : on vend tout et le bot s'arrête
            for a in shares.index[shares != 0]:
                amt = shares[a] * px[a]
                f = max(fee_min, amt * fee_rate)
                cash += amt - f; fees += f; trades += 1; shares[a] = 0
            value = cash
        if stopped is None and d in rebal and single_line:
            pick = weights.loc[d].idxmax()
            held = shares.index[shares > 0]
            if len(held) == 1 and held[0] == pick:
                eq.append(value); continue
        if stopped is None and d in rebal:
            target = weights.loc[d] * value
            delta = target - shares * px
            # ventes d'abord, puis achats
            for a in sorted(delta.index, key=lambda a: delta[a]):
                amt = delta[a]
                if abs(amt) < max(min_trade, min_trade_frac * value, 1e-9):
                    continue
                n = amt / px[a]
                if whole_shares:
                    n = np.floor(n) if n > 0 else -min(shares[a], np.ceil(-n))
                if n == 0:
                    continue
                f = max(fee_min, abs(n * px[a]) * fee_rate)
                if n > 0 and n * px[a] + f > cash:
                    n = (cash - f) / px[a]
                    if whole_shares:
                        n = np.floor(n)
                    if n <= 0:
                        continue
                shares[a] += n; cash -= n * px[a] + f; fees += f; trades += 1
            value = cash + float((shares * px).sum())
        eq.append(value)
    return Result(pd.Series(eq, index=prices.index), trades, fees, stopped)


def stats(r: Result, capital: float) -> dict:
    e = r.equity
    years = (e.index[-1] - e.index[0]).days / 365.25
    cagr = (e.iloc[-1] / capital) ** (1 / years) - 1
    daily = e.pct_change().dropna()
    vol = daily.std() * np.sqrt(252)
    dd = (e / e.cummax() - 1).min()
    yearly = e.resample("YE").last().pct_change()
    yearly.iloc[0] = e.resample("YE").last().iloc[0] / capital - 1
    return {
        "Période": f"{e.index[0]:%Y-%m} à {e.index[-1]:%Y-%m}",
        "Capital final": round(e.iloc[-1], 2),
        "Rendement annuel": f"{cagr:.1%}",
        "Volatilité": f"{vol:.1%}",
        "Sharpe (rf=0)": round(daily.mean() / daily.std() * np.sqrt(252), 2),
        "Pire baisse": f"{dd:.1%}",
        "Pire année": f"{yearly.min():.1%}",
        "Ordres": r.trades,
        "Ordres/an": round(r.trades / years, 1),
        "Frais totaux": round(r.fees, 2),
        "Coupe-circuit": "non déclenché" if r.stopped_on is None else f"{r.stopped_on:%Y-%m-%d}",
    }
