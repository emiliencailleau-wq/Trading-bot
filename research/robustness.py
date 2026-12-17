"""Recherche : robustesse de la stratégie 1 ligne et seuil de capital de la version multi-ETF."""
import itertools
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np
import pandas as pd

from bot import backtest, data, strategies

OUT = Path(__file__).resolve().parent / "results"
OUT.mkdir(exist_ok=True)


def summ(r, cap):
    e = r.equity
    yrs = (e.index[-1] - e.index[0]).days / 365.25
    cagr = (e.iloc[-1] / cap) ** (1 / yrs) - 1
    dd = (e / e.cummax() - 1).min()
    d = e.pct_change().dropna()
    return dict(cagr=round(cagr * 100, 2), maxdd=round(dd * 100, 1),
                sharpe=round(d.mean() / d.std() * np.sqrt(252), 2),
                ordres_an=round(r.trades / yrs, 1), frais=round(r.fees, 1),
                frais_pct_an=round(r.fees / cap / yrs * 100, 2))


def main():
    # ---------- 1. Stratégie 1 ligne UCITS : sensibilité aux paramètres ----------
    P1 = data.load_many(["IWDA.AS", "4GLD.DE", "XEON.DE"])
    RISKY1, CASH1 = ["IWDA.AS", "4GLD.DE"], "XEON.DE"
    rows = []
    lbs = {"1m": 21, "3m": 63, "6m": 126, "9m": 189, "12m": 252, "mix 1-3-6-12": [21, 63, 126, 252],
           "mix 3-6-12": [63, 126, 252]}
    for (name, lb), buf in itertools.product(lbs.items(), [0.0, 0.02, 0.05]):
        w = strategies.dual_momentum(P1, RISKY1, CASH1, lookback=lb, buffer=buf).loc["2010-12":]
        for cap in [200, 2000]:
            r = backtest.run(P1, w, cap, single_line=True, whole_shares=True, max_loss=1.0)
            rows.append(dict(lookback=name, buffer=buf, capital=cap, **summ(r, cap)))
    t1 = pd.DataFrame(rows)
    t1.to_csv(OUT / "1_parametres.csv", index=False)
    print(t1.to_string())

    # ---------- 2. Sensibilité à la date de départ (12m, buffer 0) ----------
    rows = []
    for lb_name, buf in [("12m", 0.0), ("mix 3-6-12", 0.02)]:
        w_all = strategies.dual_momentum(P1, RISKY1, CASH1, lookback=lbs[lb_name], buffer=buf)
        for y in range(2011, 2024):
            w = w_all.loc[f"{y}-01":]
            r = backtest.run(P1, w, 200, single_line=True, whole_shares=True, max_loss=1.0)
            bh = P1["IWDA.AS"].loc[w.index[0]:]
            s = summ(r, 200)
            rows.append(dict(strat=f"{lb_name} buf {buf}", depart=y, **s,
                             bh_cagr=round(((bh.iloc[-1] / bh.iloc[0]) ** (365.25 / (bh.index[-1] - bh.index[0]).days) - 1) * 100, 2),
                             bh_maxdd=round((bh / bh.cummax() - 1).min() * 100, 1),
                             touche_25=bool(s["maxdd"] <= -25)))
    t2 = pd.DataFrame(rows)
    t2.to_csv(OUT / "2_date_depart.csv", index=False)
    print(t2.to_string())

    # ---------- 3. Multi-ETF UCITS : à partir de quel capital ? ----------
    RISKY3 = ["IWDA.AS", "EXXT.DE", "IWDP.AS", "IBGL.AS", "IBGS.AS", "EUNH.DE", "4GLD.DE"]
    P3 = data.load_many(RISKY3 + ["XEON.DE"])
    w3 = strategies.trend_vol_target(P3, RISKY3, "XEON.DE").loc["2010-12":]
    w1 = strategies.dual_momentum(P1, RISKY1, CASH1, lookback=lbs["12m"]).loc["2010-12":]
    rows = []
    for cap in [200, 500, 1000, 2000, 3000, 5000, 10000, 25000]:
        for thr in [0.0, 0.02, 0.05]:
            r = backtest.run(P3, w3, cap, max_loss=1.0, whole_shares=True, min_trade_frac=thr)
            rows.append(dict(strat=f"multi-ETF seuil {thr:.0%}", capital=cap, **summ(r, cap)))
        r = backtest.run(P1, w1, cap, single_line=True, whole_shares=True, max_loss=1.0)
        rows.append(dict(strat="1 ligne 12m", capital=cap, **summ(r, cap)))
        bh = backtest.run(P1, pd.DataFrame({"IWDA.AS": [1.0], "4GLD.DE": [0.0], "XEON.DE": [0.0]}, index=[w1.index[0]]),
                          cap, whole_shares=True, max_loss=1.0)
        rows.append(dict(strat="acheter-garder MSCI World", capital=cap, **summ(bh, cap)))
    t3 = pd.DataFrame(rows)
    t3.to_csv(OUT / "3_capital.csv", index=False)
    print(t3.to_string())


if __name__ == "__main__":
    main()
