"""🧠 Stratège : décide s'il faut prendre position, rester dehors, sortir, ou remonter un stop.

Règles (testées sur 2021-2026, voir reports/desk/rapport.md) :
- ENTRÉE : tendance de fond 4 h haussière (EMA 20 > EMA 50, prix > EMA 200)
           ET cassure en 1 h du plus haut des 48 dernières heures, avec un volume > 1,5 x la normale,
           prix au-dessus de l'EMA 200 en 1 h.
- STOP    : 8 ATR(1 h) sous le prix, remonté à chaque bougie (jamais baissé).
- SORTIE  : la tendance 4 h se retourne (EMA 20 < EMA 50) ou le stop est touché.
- ACTUS   : l'avis de l'Analyste peut empêcher un achat, diviser la taille par 2, ou faire resserrer
            le stop à 4 ATR en cas d'événement grave. Il ne déclenche jamais d'achat à lui seul.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from ..config import DeskConfig
from .news import AssetView


@dataclass
class Proposal:
    symbol: str
    action: str                 # BUY | SELL | MOVE_STOP | HOLD
    price: float
    stop: float | None = None
    size_mult: float = 1.0
    conviction: float = 0.0
    reasons: list[str] = field(default_factory=list)

    def text(self) -> str:
        return "; ".join(self.reasons)


class Strategist:
    def __init__(self, cfg: DeskConfig):
        self.p, self.n = cfg.strategy, cfg.news

    def propose(self, symbol: str, row: pd.Series, position: dict | None, view: AssetView,
                blackout: str | None = None) -> Proposal:
        close, a = float(row["close"]), float(row["atr"])
        if pd.isna(a):
            return Proposal(symbol, "HOLD", close, reasons=["indicateurs pas encore prêts"])
        if position:
            if row["trend_down"]:
                return Proposal(symbol, "SELL", close, reasons=["la tendance 4 h se retourne (EMA 20 < EMA 50)"])
            k = self.p.trail_atr
            why = f"stop suiveur {k:g} ATR"
            if view.risk == "élevé":
                k, why = k / 2, f"actus graves : je resserre le stop à {k / 2:g} ATR"
            new_stop = close - k * a
            if new_stop > position["stop"] * 1.001:
                return Proposal(symbol, "MOVE_STOP", close, stop=new_stop, reasons=[why])
            return Proposal(symbol, "HOLD", close, reasons=["position en cours, rien à changer"])

        if not (row["breakout"] and row["trend_up"]):
            return Proposal(symbol, "HOLD", close)
        stop = close - self.p.trail_atr * a
        conviction = 0.6 + (0.15 if row["vol_ratio"] > 2.5 else 0) + 0.25 * max(-1, min(1, view.score))
        reasons = [f"cassure du plus haut 48 h ({row['highest']:,.2f}) avec volume x{row['vol_ratio']:.1f}",
                   "tendance 4 h haussière"]
        if blackout:
            return Proposal(symbol, "HOLD", close, conviction=conviction,
                            reasons=reasons + [f"mais j'attends : {blackout}"])
        if view.risk == "élevé":
            return Proposal(symbol, "HOLD", close, conviction=conviction,
                            reasons=reasons + ["mais actus graves sur cet actif, je passe mon tour"] + view.reasons[:1])
        if view.score <= self.n.block_score:
            return Proposal(symbol, "HOLD", close, conviction=conviction,
                            reasons=reasons + [f"mais actus nettement négatives ({view.score:+.2f}), je passe"])
        mult = 1.0
        if view.score <= self.n.half_size_score:
            mult = 0.5
            reasons.append(f"actus plutôt négatives ({view.score:+.2f}) : demi-taille")
        elif view.score > 0.15:
            reasons.append(f"actus favorables ({view.score:+.2f})")
        return Proposal(symbol, "BUY", close, stop=stop, size_mult=mult, conviction=round(conviction, 2),
                        reasons=reasons)
