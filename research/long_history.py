"""Recherche : 33 ans de S&P 500 (1993-2026) pour inclure 2000-2002 et 2008.
Compare acheter-garder et deux filtres de tendance simples (actions ou cash)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np
import pandas as pd

from bot import backtest, data, strategies
from robustness import summ, OUT

spy = data.load("SPY")
bil = data.load("BIL")
# Cash : BIL dès 2007 ; avant, rendement monétaire approximé à 3 %/an (prudent sur 1993-2007)
cash_ret = bil.pct_change().reindex(spy.index)
cash_ret[cash_ret.index < bil.index[0]] = 0.03 / 252
cash = (1 + cash_ret.fillna(0)).cumprod() * 100
P = pd.DataFrame({"SPY": spy, "CASH": cash}).dropna()
me = strategies.month_ends(P)


def timing(signal: pd.Series) -> pd.DataFrame:
    w = pd.DataFrame(0.0, index=me, columns=P.columns)
    w["SPY"] = signal.reindex(me).fillna(False).astype(float)
    w["CASH"] = 1 - w["SPY"]
    return w.loc["1994-01":]


sma10 = P["SPY"] > P["SPY"].rolling(210).mean()                       # moyenne 10 mois
mom12 = P["SPY"].pct_change(252) > P["CASH"].pct_change(252)           # momentum absolu 12 mois
both = sma10 | mom12                                                    # sortir seulement si les 2 sont négatifs
strats = {"SMA 10 mois": timing(sma10), "Momentum 12 mois": timing(mom12), "SMA ou momentum": timing(both),
          "Acheter-garder": pd.DataFrame({"SPY": [1.0], "CASH": [0.0]}, index=[me[me >= "1994-01-01"][0]])}
rows = []
for name, w in strats.items():
    for cap in [200, 2000]:
        r = backtest.run(P, w, cap, single_line=name != "Acheter-garder", max_loss=1.0)
        e = r.equity
        dd = e / e.cummax() - 1
        rows.append(dict(strat=name, capital=cap, **summ(r, cap),
                         dd_2000_02=round(dd.loc["2000":"2003"].min() * 100, 1),
                         dd_2008=round(dd.loc["2007-10":"2009-12"].min() * 100, 1),
                         dd_2020=round(dd.loc["2020"].min() * 100, 1),
                         dd_2022=round(dd.loc["2022"].min() * 100, 1)))
t = pd.DataFrame(rows)
t.to_csv(OUT / "4_long_historique.csv", index=False)
print(t.to_string())
