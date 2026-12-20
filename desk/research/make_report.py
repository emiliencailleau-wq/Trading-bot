"""Produit reports/desk/ : courbe de capital, trades, résultats par année et par niveau de frais.

    python -m desk.research.make_report
"""
from __future__ import annotations

from pathlib import Path

import matplotlib
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from desk.backtest import load, run, summary  # noqa: E402
from desk.config import DeskConfig  # noqa: E402

OUT = Path(__file__).resolve().parents[2] / "reports" / "desk"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    cfg = DeskConfig()
    res = run(cfg)
    eq, trades = res["equity"], res["trades"]
    trades.drop(columns=["target", "entry_order_id", "stop_order_id"]).to_csv(OUT / "trades.csv", index=False)
    rows = [{"période": "2021-2026 (tout)", **summary(res, cfg.risk.capital)}]
    for name, s, e in [("2021-2023 (apprentissage)", None, "2024-01-01"), ("2024-2026 (test)", "2024-01-01", None)]:
        rows.append({"période": name, **summary(run(cfg, start=s, end=e), cfg.risk.capital)})
    for fee in (0.001, 0.004):
        c = DeskConfig()
        c.risk.taker_fee = fee
        rows.append({"période": f"2021-2026, frais {fee:.1%}/côté", **summary(run(c), c.risk.capital)})
    pd.DataFrame(rows).to_csv(OUT / "resultats.csv", index=False)

    yearly = eq.resample("YE").last()
    yearly = pd.concat([pd.Series([cfg.risk.capital], index=[eq.index[0]]), yearly]).pct_change().dropna()
    bh = {}
    for s in ("BTCUSDT", "ETHUSDT", "SOLUSDT"):
        c = load(s)["close"].reindex(eq.index).ffill()
        bh[s[:3]] = c / c.iloc[0]
    bh = pd.DataFrame(bh)
    bh_eq = cfg.risk.capital * bh.mean(axis=1)
    by = pd.DataFrame({"salle_%": (100 * yearly).round(1),
                       "achat_conserve_%": (100 * bh_eq.resample("YE").last().pct_change()
                                            .fillna(bh_eq.resample("YE").last().iloc[0] / cfg.risk.capital - 1)).round(1)})
    by.index = by.index.year
    by.to_csv(OUT / "par_annee.csv")

    fig, (a1, a2) = plt.subplots(2, 1, figsize=(11, 7), sharex=True, gridspec_kw={"height_ratios": [3, 1]})
    a1.plot(eq.index, eq, color="#1f5fa8", lw=1.6, label="Salle de marché (BTC, ETH, SOL, 500 €)")
    a1.plot(bh_eq.index, bh_eq, color="#999999", lw=1, alpha=0.8, label="Achat-conservation 1/3 chacun")
    a1.axhline(cfg.risk.capital * (1 - cfg.risk.max_drawdown), color="#c0392b", ls="--", lw=1, label="Coupe-circuit -25 %")
    a1.set_yscale("log")
    a1.set_ylabel("Capital (USDC, échelle log)")
    a1.legend(loc="upper left", frameon=False)
    a1.set_title("Backtest de la salle à 4 agents, 1 h, frais OKX 0,20 % + 0,05 % de glissement par côté")
    dd = 100 * (eq / eq.cummax() - 1)
    a2.fill_between(dd.index, dd, 0, color="#1f5fa8", alpha=0.3)
    a2.set_ylabel("Baisse depuis\nle plus haut (%)")
    for a in (a1, a2):
        a.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(OUT / "equity.png", dpi=130)
    print(pd.DataFrame(rows).to_string())
    print(by)


if __name__ == "__main__":
    main()
