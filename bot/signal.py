"""Signal du bot réel (petit capital) : dual momentum sur 1 seule ligne.

Chaque mois : on compare la performance sur 12 mois des ETF actions monde et or.
Le meilleur est acheté s'il bat le monétaire, sinon on va au monétaire."""
from dataclasses import dataclass

import pandas as pd

from bot import data

# Yahoo ticker -> contrat IBKR (symbole, bourse principale, devise)
UNIVERSE = {
    "IWDA.AS": {"symbol": "IWDA", "exchange": "AEB", "currency": "EUR", "name": "iShares Core MSCI World"},
    "4GLD.DE": {"symbol": "4GLD", "exchange": "IBIS", "currency": "EUR", "name": "Xetra-Gold"},
    "XEON.DE": {"symbol": "XEON", "exchange": "IBIS", "currency": "EUR", "name": "Xtrackers EUR Overnight Rate"},
}
RISKY = ["IWDA.AS", "4GLD.DE"]
CASH = "XEON.DE"
LOOKBACK = 252  # environ 12 mois de séances


@dataclass
class Signal:
    target: str           # ticker Yahoo choisi
    momentum: dict        # perf 12 mois par ticker
    last_prices: dict     # dernier cours connu
    as_of: pd.Timestamp


def compute(prices: pd.DataFrame | None = None) -> Signal:
    if prices is None:
        prices = data.load_many(list(UNIVERSE), refresh=True)
    mom = prices.iloc[-1] / prices.iloc[-1 - LOOKBACK] - 1
    best = mom[RISKY].idxmax()
    target = best if mom[best] > mom[CASH] else CASH
    return Signal(target, mom.round(4).to_dict(), prices.iloc[-1].to_dict(), prices.index[-1])
