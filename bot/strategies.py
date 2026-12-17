"""Stratégies : renvoient les poids cibles (somme <= 1) à chaque date de rééquilibrage."""
import numpy as np
import pandas as pd


def month_ends(prices: pd.DataFrame) -> pd.DatetimeIndex:
    return prices.groupby(prices.index.to_period("M")).tail(1).index


def dual_momentum(prices: pd.DataFrame, risky: list[str], cash: str, lookback: int | list[int] = 252,
                  buffer: float = 0.0) -> pd.DataFrame:
    """Petit capital : 1 seule ligne. On prend l'actif risqué au meilleur momentum
    s'il bat le monétaire, sinon on reste au monétaire."""
    lbs = [lookback] if isinstance(lookback, int) else lookback
    rets = sum(prices.pct_change(lb) for lb in lbs) / len(lbs)  # moyenne de plusieurs horizons
    w = pd.DataFrame(0.0, index=month_ends(prices), columns=prices.columns)
    prev = cash
    for d in w.index:
        r = rets.loc[d]
        if r[risky].isna().any():
            w.loc[d, cash] = 1.0
            continue
        best = r[risky].idxmax()
        pick = best if r[best] > r[cash] else cash
        # buffer : on ne change de ligne que si la nouvelle bat l'actuelle d'au moins `buffer`
        if pick != prev and r[pick] - r[prev] < buffer:
            pick = prev
        w.loc[d, pick] = 1.0
        prev = pick
    return w


def trend_vol_target(prices: pd.DataFrame, risky: list[str], cash: str, sma: int = 200,
                     vol_window: int = 63, target_vol: float = 0.10) -> pd.DataFrame:
    """Version complète : chaque ETF n'est détenu que si son cours est au-dessus de sa
    moyenne 200 jours. Poids inversement proportionnels à la volatilité, portefeuille
    ramené à une volatilité cible ; le reste va au monétaire."""
    ma = prices.rolling(sma).mean()
    daily = prices.pct_change()
    vol = daily.rolling(vol_window).std() * np.sqrt(252)
    w = pd.DataFrame(0.0, index=month_ends(prices), columns=prices.columns)
    for d in w.index:
        on = [a for a in risky if not np.isnan(ma.loc[d, a]) and prices.loc[d, a] > ma.loc[d, a]]
        if on:
            inv = 1 / vol.loc[d, on]
            raw = inv / inv.sum()
            cov = daily.loc[:d, on].tail(vol_window).cov() * 252
            pvol = float(np.sqrt(raw @ cov @ raw))
            scale = min(1.0, target_vol / pvol) if pvol > 0 else 1.0
            w.loc[d, on] = raw * scale
        w.loc[d, cash] = 1.0 - w.loc[d, risky].sum()
    return w
