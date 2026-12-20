"""Robustesse de la stratégie crypto V1 sur 2017-2026 (Binance, 4h).

    python -m crypto.binance_vision --symbol BTCUSDT   # puis ETHUSDT
    python research/crypto_robustness.py

1. V1 année par année        2. date de départ
3. voisinage des paramètres   4. variantes de structure (sorties, entrée)
5. walk-forward 2017-2021 / 2022-2026, et ETH comme marché hors échantillon
6. Monte Carlo sur l'ordre des trades (pire baisse probable)
"""
import sys
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from crypto.backtest import RiskConfig, run, stats  # noqa: E402
from crypto.data import load_csv, resample  # noqa: E402
from crypto.strategy import StrategyConfig  # noqa: E402

OUT = ROOT / "research" / "results" / "crypto"
BPY = 6 * 365
RISK = RiskConfig()
KEYS = ["perf_annuelle_%", "pire_baisse_%", "sharpe", "nb_trades", "taux_gain_%", "profit_factor", "R_moyen", "temps_investi_%"]

VARIANTS = {
    "V1 (spec)": StrategyConfig(),
    "V1 sans objectif, sortie tendance": StrategyConfig(tp_atr=None),
    "V1 + stop suiveur 3 ATR, sans objectif": StrategyConfig(tp_atr=None, trail_atr=3.0),
    "entrée état EMA20>EMA50, SL 2 / TP 4": StrategyConfig(entry_mode="state"),
    "entrée état + stop suiveur 3 ATR": StrategyConfig(entry_mode="state", tp_atr=None, trail_atr=3.0),
}


def bt(df, cfg, start=None, end=None, risk=RISK):
    d = df.loc[:end] if end else df
    s = d.index[d.index.searchsorted(pd.Timestamp(start, tz="UTC"))] if start else None
    res = run(d, cfg, risk, start=s)
    return res, stats(res, d, BPY)


def row(name, st):
    return {"config": name, **{k: round(st[k], 2) for k in KEYS}}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    btc = resample(load_csv(ROOT / "data/binance_BTCUSDT_1h.csv"), "4h")
    eth = resample(load_csv(ROOT / "data/binance_ETHUSDT_1h.csv"), "4h")
    pd.set_option("display.width", 220)

    # 1. année par année
    res, _ = bt(btc, StrategyConfig())
    eq = res.equity
    yearly = eq.resample("YE").last().pct_change()
    yearly.iloc[0] = eq.resample("YE").last().iloc[0] / eq.iloc[0] - 1
    bh = btc["close"].reindex(eq.index).resample("YE").last().pct_change()
    trades = pd.DataFrame([t.__dict__ for t in res.trades])
    trades["year"] = pd.to_datetime(trades["entry_time"]).dt.year
    t1 = pd.DataFrame({"V1_%": 100 * yearly.values, "BTC_%": 100 * bh.values}, index=yearly.index.year)
    t1["trades"] = trades.groupby("year").size().reindex(t1.index).fillna(0).astype(int)
    t1["R_total"] = trades.groupby("year")["r_multiple"].sum().reindex(t1.index).fillna(0).round(1)
    t1.round(1).to_csv(OUT / "1_par_annee.csv")
    print("1. année par année\n", t1.round(1))

    # 2. date de départ
    rows = [row(f"départ {y}", bt(btc, StrategyConfig(), start=f"{y}-01-01")[1]) for y in range(2018, 2026)]
    t2 = pd.DataFrame(rows); t2.to_csv(OUT / "2_date_depart.csv", index=False)
    print("\n2. date de départ\n", t2)

    # 3. voisinage des paramètres de V1
    rows = []
    for (f, s), adx_min, (sl, tp), rsi_max in product([(10, 30), (20, 50), (30, 100)], [15, 20, 25],
                                                      [(1.5, 3.0), (2.0, 4.0), (3.0, 6.0)], [70, 100]):
        cfg = StrategyConfig(ema_fast=f, ema_slow=s, adx_min=adx_min, sl_atr=sl, tp_atr=tp, rsi_max=rsi_max)
        rows.append({"ema": f"{f}/{s}", "adx>": adx_min, "sl/tp": f"{sl}/{tp}", "rsi<": rsi_max,
                     **row("", bt(btc, cfg)[1])})
    t3 = pd.DataFrame(rows).drop(columns="config"); t3.to_csv(OUT / "3_parametres.csv", index=False)
    print("\n3. voisinage (54 combinaisons) : part rentable =",
          f"{(t3['perf_annuelle_%'] > 0).mean():.0%}, médiane perf/an = {t3['perf_annuelle_%'].median():.2f} %")
    print(t3.sort_values("sharpe", ascending=False).head(8))
    print("V1 rang sharpe :", int(t3["sharpe"].rank(ascending=False)[(t3.ema == "20/50") & (t3["adx>"] == 20) & (t3["sl/tp"] == "2.0/4.0") & (t3["rsi<"] == 70)].iloc[0]), "/ 54")

    # 4 + 5. variantes, walk-forward et ETH
    rows = []
    for name, cfg in VARIANTS.items():
        for label, kw, data in [("BTC 2017-2026", {}, btc), ("BTC 2017-2021 (calage)", {"end": "2021-12-31"}, btc),
                                ("BTC 2022-2026 (hors échantillon)", {"start": "2022-01-01"}, btc),
                                ("ETH 2017-2026 (autre marché)", {}, eth)]:
            rows.append({"période": label, **row(name, bt(data, cfg, **kw)[1])})
    t4 = pd.DataFrame(rows); t4.to_csv(OUT / "4_variantes_walkforward.csv", index=False)
    print("\n4-5. variantes / walk-forward / ETH\n", t4.to_string())

    # 6. Monte Carlo sur l'ordre des trades (R multiples, risque 1 %)
    rng = np.random.default_rng(42)
    for name in ["V1 (spec)", "V1 + stop suiveur 3 ATR, sans objectif"]:
        r = np.array([t.r_multiple for t in bt(btc, VARIANTS[name])[0].trades])
        dds = []
        for _ in range(5000):
            path = np.cumprod(1 + 0.01 * rng.choice(r, size=len(r), replace=True))
            dds.append((path / np.maximum.accumulate(path) - 1).min())
        dds = 100 * np.array(dds)
        streak = max(len(s) for s in "".join("L" if x < 0 else "W" for x in r).split("W"))
        print(f"\n6. Monte Carlo {name}: {len(r)} trades, pire baisse médiane {np.median(dds):.1f} %, "
              f"5 % des cas pire que {np.percentile(dds, 5):.1f} %, plus longue série de pertes réelle {streak}")


if __name__ == "__main__":
    main()
