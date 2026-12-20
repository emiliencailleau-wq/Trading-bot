"""🏦 La salle de marché : fait travailler les 4 agents ensemble, dans le même ordre en backtest et en réel.

À chaque bougie 1 h clôturée, pour chaque paire :
  1. 📰 l'Analyste actus met à jour son avis (toutes les 15 min) ;
  2. 🧠 le Stratège propose : acheter, vendre, remonter le stop ou ne rien faire ;
  3. 🛡️ le Superviseur accorde ou refuse (veto sur les achats) ;
  4. ⚡ le Trader exécute et pose le stop sur l'exchange.
Entre deux bougies (toutes les ~20 s), le Trader surveille les stops et le Superviseur le capital.
"""
from __future__ import annotations

import logging

import pandas as pd

from .agents.news import NewsAnalyst, NewsBrief, neutral
from .agents.strategist import Strategist
from .agents.supervisor import Context, Supervisor
from .agents.trader import Trader, iso
from .config import DeskConfig

log = logging.getLogger("desk")


class TradingRoom:
    def __init__(self, cfg: DeskConfig, broker, store, journal, news: NewsAnalyst | None = None):
        self.cfg, self.broker, self.store, self.journal = cfg, broker, store, journal
        self.news = news
        self.strategist = Strategist(cfg)
        self.supervisor = Supervisor(cfg, journal)
        self.trader = Trader(cfg, broker, store, journal)
        self.brief: NewsBrief = neutral()
        self._prices: dict[str, float] = {}

    # ------------------------------------------------------------------ état
    @property
    def paused(self) -> bool:
        return bool(self.store.get("paused", False))

    def set_paused(self, value: bool, why: str = "") -> None:
        self.store.set("paused", value)
        if value:
            self.journal.say("superviseur", f"⏸️ PAUSE : {why} Les positions gardent leur stop. /resume pour relancer.",
                             "warning", alert=True)
        else:
            self.journal.say("superviseur", "▶️ reprise : nouvelles entrées autorisées.", alert=True)

    def price(self, symbol: str) -> float:
        return self._prices.get(symbol) or self.broker.last_price(symbol)

    def equity(self, use_cache: bool = True) -> float:
        eq = self.cfg.risk.capital + self.store.realized_pnl()
        for t in self.store.open_trades():
            px = self.price(t["symbol"]) if use_cache else self.broker.last_price(t["symbol"])
            eq += t["qty"] * (px - t["entry_price"]) - t["fees"]
        return eq

    def exposure_value(self) -> float:
        return sum(t["qty"] * self.price(t["symbol"]) for t in self.store.open_trades())

    def _day(self) -> str:
        return iso(self.broker.now_ms())[:10]

    def context(self, data_age_min: float) -> Context:
        day = self._day()
        eq = self.equity()
        if self.store.get("day") != day:
            self.store.set("day", day)
            self.store.set("day_start_equity", eq)
        return Context(equity=eq, day_start_equity=self.store.get("day_start_equity", eq),
                       open_positions=len(self.store.open_trades()), exposure=self.exposure_value() / max(eq, 1e-9),
                       trades_today=len(self.store.trades_since(day)), paused=self.paused, data_age_min=data_age_min)

    # ------------------------------------------------------------------ boucles
    def on_tick(self) -> None:
        self.trader.watch()
        if self.supervisor.check_drawdown(self.equity(), self.paused):
            self.set_paused(True, f"capital {self.equity():,.2f} sous le plancher "
                                  f"(-{self.cfg.risk.max_drawdown:.0%}).")

    def on_bar(self, symbol: str, row: pd.Series, bar_ms: int, data_age_min: float = 0.0) -> None:
        """Décision sur une bougie close (bar_ms = heure d'ouverture de la bougie)."""
        if bar_ms <= self.store.get(f"last_bar:{symbol}", 0):
            return
        self._prices[symbol] = float(row["close"])
        pos = self.store.open_trade_for(symbol)
        view = self.brief.view(symbol)
        p = self.strategist.propose(symbol, row, pos, view, self.brief.blackout)
        if p.action == "MOVE_STOP":
            log.debug("%s : stop remonté à %.2f", symbol, p.stop)
        elif p.action != "HOLD" or (p.reasons and p.conviction):
            self.journal.say("stratege", f"{symbol} → {p.action}" + (f" ({p.text()})" if p.reasons else ""))
        if p.action != "HOLD":
            ok, why = self.supervisor.review(p, self.context(data_age_min))
            if p.action == "BUY" or not ok:
                self.journal.say("superviseur", f"{symbol} : {'✅' if ok else '⛔'} {why}")
            self.store.decision(iso(bar_ms), symbol, "superviseur", p.action, f"{ok} {why} | {p.text()}")
            if ok:
                if p.action == "BUY":
                    self.trader.buy(p, self.equity(), self.exposure_value())
                elif p.action == "SELL":
                    self.trader.sell(pos, p.text())
                elif p.action == "MOVE_STOP":
                    self.trader.move_stop(pos, p.stop)
        self.store.set(f"last_bar:{symbol}", bar_ms)

    def status(self) -> str:
        eq = self.equity(use_cache=False)
        closed = self.store.closed_trades()
        wins = sum(1 for t in closed if t["pnl"] > 0)
        lines = [f"🏦 Capital {eq:,.2f} USDC (départ {self.cfg.risk.capital:,.0f}, {eq / self.cfg.risk.capital - 1:+.1%}) | "
                 f"{len(closed)} trades clos, {wins} gagnants" + (" | ⏸️ PAUSE" if self.paused else "")]
        for t in self.store.open_trades():
            px = self.broker.last_price(t["symbol"])
            lines.append(f"• {t['symbol']} {t['qty']:g} depuis {t['entry_time'][:16]} à {t['entry_price']:,.2f}, "
                         f"latent {t['qty'] * (px - t['entry_price']):+,.2f}, stop {t['stop']:,.2f}")
        lines.append(f"📰 {self.brief.summary}")
        return "\n".join(lines)
