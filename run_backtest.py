"""Lance tous les backtests et écrit reports/backtest.md + graphiques."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from bot import backtest, data, strategies

OUT = Path(__file__).resolve().parent / "reports"
OUT.mkdir(exist_ok=True)
runs = {}

# 1) Version 200 € : dual momentum, proxies US longue histoire (USD), 2007+
p = data.load_many(["SPY", "EFA", "GLD", "BIL"])
w = strategies.dual_momentum(p, ["SPY", "EFA", "GLD"], "BIL").loc["2008-06":]
runs["A. Dual momentum 1 ligne, 200 (proxies US)"] = (p, w, 200, dict(single_line=True))
runs["A2. Idem sans coupe-circuit"] = (p, w, 200, dict(single_line=True, max_loss=1.0))

# 2) Même chose avec les vrais ETF UCITS en EUR, parts entières
p = data.load_many(["IWDA.AS", "4GLD.DE", "XEON.DE"])
w = strategies.dual_momentum(p, ["IWDA.AS", "4GLD.DE"], "XEON.DE").loc["2010-12":]
runs["B. Dual momentum 1 ligne, 200 EUR (ETF UCITS réels, parts entières)"] = (p, w, 200, dict(single_line=True, whole_shares=True))

# 3) Version complète 8 ETF, 10 000 fictifs (paper trading)
risky = ["SPY", "EFA", "EEM", "TLT", "IEF", "GLD", "DBC", "VNQ"]
p = data.load_many(risky + ["BIL"])
w = strategies.trend_vol_target(p, risky, "BIL").loc["2008-06":]
runs["C. Trend following 8 ETF, 10 000 (proxies US)"] = (p, w, 10_000, dict(min_trade=100))
runs["D. Même stratégie 8 ETF avec seulement 200"] = (p, w, 200, dict(min_trade=0))

# Référence : acheter et garder les actions
p = data.load_many(["SPY", "BIL"])
w = pd.DataFrame({"SPY": [1.0], "BIL": [0.0]}, index=[pd.Timestamp("2008-06-30")])
runs["Réf. Acheter et garder S&P 500, 200"] = (p, w, 200, dict())
runs["Réf2. Idem sans coupe-circuit"] = (p, w, 200, dict(max_loss=1.0))

rows, curves = {}, {}
for name, (p, w, cap, kw) in runs.items():
    r = backtest.run(p, w, cap, **kw)
    rows[name] = backtest.stats(r, cap)
    curves[name] = r.equity / cap

table = pd.DataFrame(rows)
(OUT / "backtest_table.md").write_text(table.to_markdown())
print(table.to_string())

fig, ax = plt.subplots(figsize=(11, 6))
for name, c in curves.items():
    ax.plot(c.index, c.values, label=name, lw=1.4)
ax.set_yscale("log"); ax.set_ylabel("Valeur (base 1)"); ax.grid(alpha=.3); ax.legend(fontsize=8)
fig.tight_layout(); fig.savefig(OUT / "equity.png", dpi=120)
