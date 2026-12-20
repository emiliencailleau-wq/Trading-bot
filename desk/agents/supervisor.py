"""🛡️ Superviseur : chef de salle et contrôleur des risques. Il a un droit de veto sur chaque achat.

Il ne bloque jamais une vente ou une remontée de stop (elles réduisent le risque).
Contrôles avant chaque achat :
  coupe-circuit (-25 % : PAUSE + alerte, aucune vente forcée), perte du jour (-3 %), nombre de positions,
  exposition totale, nombre de trades du jour, fraîcheur des données, frais vs distance du stop.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..config import DeskConfig
from .strategist import Proposal


@dataclass
class Context:
    equity: float
    day_start_equity: float
    open_positions: int
    exposure: float          # valeur des positions / capital
    trades_today: int
    paused: bool
    data_age_min: float      # âge de la dernière bougie close, en minutes


class Supervisor:
    def __init__(self, cfg: DeskConfig, journal):
        self.cfg, self.r, self.journal = cfg, cfg.risk, journal

    def review(self, p: Proposal, ctx: Context) -> tuple[bool, str]:
        if p.action != "BUY":
            return True, "réduit le risque, accordé"
        r = self.r
        if ctx.paused:
            return False, "salle en PAUSE (coupe-circuit ou commande /pause)"
        if ctx.equity <= ctx.day_start_equity * (1 - r.daily_loss_limit):
            return False, f"perte du jour ≥ {r.daily_loss_limit:.0%} : plus d'achat avant demain"
        if ctx.open_positions >= r.max_positions:
            return False, f"déjà {ctx.open_positions} positions ouvertes (max {r.max_positions})"
        if ctx.exposure >= r.max_exposure - 0.05:
            return False, f"exposition déjà à {ctx.exposure:.0%} du capital"
        if ctx.trades_today >= r.max_trades_per_day:
            return False, f"{ctx.trades_today} achats aujourd'hui (max {r.max_trades_per_day}) : on évite de brûler des frais"
        if ctx.data_age_min > 90:
            return False, f"données trop vieilles ({ctx.data_age_min:.0f} min) : je n'achète pas à l'aveugle"
        if p.stop is None or p.stop >= p.price:
            return False, "stop invalide"
        dist = (p.price - p.stop) / p.price
        if dist < r.min_stop_to_cost * self.cfg.round_trip_cost:
            return False, f"stop trop proche ({dist:.2%}) par rapport aux frais"
        return True, f"accordé (risque {r.risk_per_trade * p.size_mult:.1%} du capital, stop à {dist:.1%})"

    def check_drawdown(self, equity: float, paused: bool) -> bool:
        """True s'il faut mettre la salle en pause."""
        floor = self.r.capital * (1 - self.r.max_drawdown)
        return equity <= floor and not paused
