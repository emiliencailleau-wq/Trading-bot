"""Backtest de la stratégie crypto V1 (BTC/USDC, trend following long-only).

    python run_crypto_backtest.py            # données en cache
    python run_crypto_backtest.py --refresh  # retélécharge les bougies
"""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from crypto.backtest import RiskConfig, run, stats
from crypto.data import load_1h, load_csv, resample
from crypto.strategy import StrategyConfig

OUT = Path(__file__).resolve().parent / "reports" / "crypto"
BARS_PER_YEAR = {"1h": 24 * 365, "4h": 6 * 365}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--csv", help="bougies 1h issues de crypto/fetch_ccxt.py (sinon Yahoo, ~2 ans)")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    raw = load_csv(args.csv) if args.csv else load_1h(refresh=args.refresh)

    scenarios = {
        "frais spec (0,10/0,26 % + 0,05 % slip)": RiskConfig(),
        "frais élevés (0,25/0,40 % + 0,10 % slip)": RiskConfig(maker_fee=0.0025, taker_fee=0.0040, slippage=0.0010),
        "sans frais (référence)": RiskConfig(maker_fee=0, taker_fee=0, slippage=0),
    }
    rows, curves = [], {}
    for tf in ("4h", "1h"):
        df = resample(raw, tf)
        # même période de trading pour 1h et 4h : on démarre quand l'EMA 200 en 4h est chaude
        start = resample(raw, "4h").index[200]
        start = df.index[df.index.searchsorted(start)]
        for name, risk in scenarios.items():
            res = run(df, StrategyConfig(), risk, start=start)
            s = stats(res, df, BARS_PER_YEAR[tf])
            rows.append({"timeframe": tf, "scénario": name, **s})
            if name.startswith("frais spec"):
                curves[tf] = res.equity
                pd.DataFrame([t.__dict__ for t in res.trades]).to_csv(OUT / f"trades_{tf}.csv", index=False)
                if getattr(res, "open_trade", None) is not None:
                    print(f"[{tf}] position encore ouverte :", res.open_trade)

    table = pd.DataFrame(rows)
    table.to_csv(OUT / "resultats.csv", index=False)
    with pd.option_context("display.width", 250, "display.max_columns", 30, "display.float_format", "{:.2f}".format):
        print(table.T)

    fig, ax = plt.subplots(figsize=(11, 5))
    for tf, eq in curves.items():
        ax.plot(eq.index, eq.values, label=f"Stratégie V1 {tf}")
    bh = raw["close"].loc[curves["4h"].index[0]:]
    ax.plot(bh.index, 500 * bh / bh.iloc[0], label="Buy & hold BTC", alpha=0.5, color="grey")
    ax.set_ylabel("Capital (USDC)")
    ax.set_title("BTC/USDC – trend following V1, capital 500, risque 1 %/trade")
    ax.grid(alpha=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(OUT / "equity.png", dpi=120)


if __name__ == "__main__":
    main()
