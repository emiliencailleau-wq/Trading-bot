"""Backtest de la stratégie crypto V1 (BTC/USDC, trend following long-only).

    python run_crypto_backtest.py            # données en cache
    python run_crypto_backtest.py --refresh  # retélécharge les bougies
"""
import argparse
from itertools import product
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

    fees = {
        "frais spec": RiskConfig(),
        "frais élevés": RiskConfig(maker_fee=0.0025, taker_fee=0.0040, slippage=0.0010),
    }
    strategies = {
        "V1 (TP 4 ATR)": StrategyConfig(),
        "V1.1 (stop suiveur 3 ATR)": StrategyConfig(tp_atr=None, trail_atr=3.0),
    }
    rows, curves = [], {}
    start_4h = resample(raw, "4h").index[201]
    for tf in ("4h", "1h"):
        df = resample(raw, tf)
        start = df.index[df.index.searchsorted(start_4h)]  # même période en 1h et en 4h
        for (sname, strat), (fname, risk) in product(strategies.items(), fees.items()):
            res = run(df, strat, risk, start=start)
            rows.append({"timeframe": tf, "stratégie": sname, "frais": fname, **stats(res, df, BARS_PER_YEAR[tf])})
            if fname == "frais spec" and tf == "4h":
                curves[sname] = res.equity
                tag = "v1" if sname.startswith("V1 (") else "v1_1"
                pd.DataFrame([t.__dict__ for t in res.trades]).to_csv(OUT / f"trades_{tf}_{tag}.csv", index=False)

    table = pd.DataFrame(rows)
    table.to_csv(OUT / "resultats.csv", index=False)
    with pd.option_context("display.width", 250, "display.max_columns", 30, "display.float_format", "{:.2f}".format):
        print(table.T)

    fig, ax = plt.subplots(figsize=(11, 5))
    for name, eq in curves.items():
        ax.plot(eq.index, eq.values, label=f"{name}, 4h")
    bh = raw["close"].loc[next(iter(curves.values())).index[0]:]
    ax.plot(bh.index, 500 * bh / bh.iloc[0], label="Buy & hold BTC", alpha=0.5, color="grey")
    ax.set_yscale("log")
    ax.set_ylabel("Capital (USDC, échelle log)")
    ax.set_title("BTC – trend following 4h, capital 500, risque 1 %/trade (Binance 2017-2026)")
    ax.grid(alpha=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(OUT / "equity.png", dpi=120)


if __name__ == "__main__":
    main()
