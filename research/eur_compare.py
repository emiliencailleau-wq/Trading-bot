"""Recherche : sur les vrais ETF UCITS en EUR (2010-2026), 200 EUR, parts entières, frais IBKR."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pandas as pd

from bot import backtest, data, strategies
from robustness import summ, OUT

P = data.load_many(["IWDA.AS", "4GLD.DE", "XEON.DE"])
me = strategies.month_ends(P)
start = "2010-12"


def one_line(choice: pd.Series) -> pd.DataFrame:
    w = pd.DataFrame(0.0, index=me, columns=P.columns)
    for d in me:
        w.loc[d, choice.get(d, "XEON.DE")] = 1.0
    return w.loc[start:]


sma = P["IWDA.AS"] > P["IWDA.AS"].rolling(210).mean()
c_sma = pd.Series({d: "IWDA.AS" if sma[d] else "XEON.DE" for d in me})
c_sma_gold = pd.Series({d: "IWDA.AS" if sma[d] else ("4GLD.DE" if P["4GLD.DE"][d] > P["4GLD.DE"].rolling(210).mean()[d] else "XEON.DE") for d in me})
strats = {
    "Dual momentum 12m (actuel)": strategies.dual_momentum(P, ["IWDA.AS", "4GLD.DE"], "XEON.DE").loc[start:],
    "World + filtre SMA 10 mois": one_line(c_sma),
    "World + SMA 10 mois, sinon or si tendance": one_line(c_sma_gold),
    "Acheter-garder World": pd.DataFrame({"IWDA.AS": [1.0], "4GLD.DE": [0.0], "XEON.DE": [0.0]}, index=[me[me >= "2010-12-01"][0]]),
}
rows = []
for name, w in strats.items():
    for cap in [200, 1000]:
        r = backtest.run(P, w, cap, single_line=True, whole_shares=True, max_loss=1.0)
        e = r.equity; dd = e / e.cummax() - 1
        rows.append(dict(strat=name, capital=cap, **summ(r, cap),
                         dd_2020=round(dd.loc["2020"].min() * 100, 1), dd_2022=round(dd.loc["2022"].min() * 100, 1)))
t = pd.DataFrame(rows); t.to_csv(OUT / "5_eur_comparaison.csv", index=False); print(t.to_string())
