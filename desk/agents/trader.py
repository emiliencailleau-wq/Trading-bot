"""⚡ Trader : exécute les décisions validées. Calcule la taille, passe les ordres, pose et déplace
les stops SUR l'exchange, et vérifie en continu que chaque position est protégée."""
from __future__ import annotations

from datetime import datetime, timezone

from crypto.broker import Fill

from ..config import DeskConfig
from .strategist import Proposal


def iso(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat(timespec="seconds")


class Trader:
    def __init__(self, cfg: DeskConfig, broker, store, journal):
        self.cfg, self.r, self.broker, self.store, self.journal = cfg, cfg.risk, broker, store, journal
        self.on_close = lambda trade, pnl: None

    def size(self, p: Proposal, equity: float, exposure_value: float) -> float:
        price = self.broker.last_price(p.symbol)
        dist = p.price - p.stop  # distance du stop proposée, appliquée au prix réel
        qty = equity * self.r.risk_per_trade * p.size_mult / dist
        room = max(0.0, equity * self.r.max_exposure - exposure_value)
        cash = min(self.broker.free_quote(), equity - exposure_value) * 0.98
        qty = min(qty, equity * self.r.max_position_frac / price, room / price, max(cash, 0) / price)
        return self.broker.amount(p.symbol, qty)

    def buy(self, p: Proposal, equity: float, exposure_value: float) -> bool:
        qty = self.size(p, equity, exposure_value)
        price = self.broker.last_price(p.symbol)
        if qty <= 0 or qty * price < self.broker.min_cost(p.symbol):
            self.journal.say("trader", f"{p.symbol} : taille {qty} trop petite pour l'exchange, ordre annulé.", "warning")
            return False
        fill = self.broker.market_buy(p.symbol, qty)
        stop = fill.price - (p.price - p.stop)
        stop_id = self.broker.place_stop(p.symbol, fill.qty, stop)
        now = self.broker.now_ms()
        self.store.insert_trade(symbol=p.symbol, entry_time=iso(now), entry_price=fill.price, qty=fill.qty,
                                initial_stop=stop, stop=stop, target=None, fees=fill.fee,
                                entry_order_id=fill.order_id, stop_order_id=stop_id)
        risk = fill.qty * (fill.price - stop)
        self.journal.say("trader", f"🟢 ACHAT {fill.qty:g} {p.symbol} à {fill.price:,.2f} "
                                   f"({fill.qty * fill.price:,.2f} USDC). Stop posé à {stop:,.2f}, risque {risk:,.2f}.",
                         alert=True)
        return True

    def close(self, t: dict, fill: Fill, reason: str) -> float:
        fees = t["fees"] + fill.fee
        pnl = fill.qty * fill.price - t["qty"] * t["entry_price"] - fees
        risk = t["qty"] * (t["entry_price"] - t["initial_stop"])
        self.store.update_trade(t["id"], exit_time=iso(self.broker.now_ms()), exit_price=fill.price, reason=reason,
                                fees=fees, pnl=pnl, r_multiple=pnl / risk if risk > 0 else 0.0)
        emoji = "✅" if pnl > 0 else "🔴"
        self.journal.say("trader", f"{emoji} VENTE {t['symbol']} ({reason}) à {fill.price:,.2f}. "
                                   f"Résultat {pnl:+,.2f} USDC ({pnl / risk if risk > 0 else 0:+.1f} R).", alert=True)
        self.on_close(t, pnl)
        return pnl

    def sell(self, t: dict, reason: str) -> None:
        self.broker.cancel(t["symbol"], t["stop_order_id"])
        st = self.broker.stop_status(t["symbol"], t["stop_order_id"])
        if st.state == "closed" and st.fill:
            self.close(t, st.fill, "stop")
            return
        self.close(t, self.broker.market_sell(t["symbol"], t["qty"]), reason)

    def move_stop(self, t: dict, new_stop: float) -> None:
        self.broker.cancel(t["symbol"], t["stop_order_id"])
        st = self.broker.stop_status(t["symbol"], t["stop_order_id"])
        if st.state == "closed" and st.fill:
            self.close(t, st.fill, "stop")
            return
        oid = self.broker.place_stop(t["symbol"], t["qty"], new_stop)
        self.store.update_trade(t["id"], stop=new_stop, stop_order_id=oid)

    def watch(self) -> None:
        """À chaque tick : un stop est-il parti ? un stop a-t-il disparu ?"""
        for t in self.store.open_trades():
            self.broker.last_price(t["symbol"])  # en paper, déclenche les stops simulés
            st = self.broker.stop_status(t["symbol"], t["stop_order_id"])
            if st.state == "closed" and st.fill:
                self.close(t, st.fill, "stop")
            elif st.state == "canceled":
                self.journal.say("trader", f"⚠️ stop de {t['symbol']} absent sur l'exchange : je le repose.",
                                 "warning", alert=True)
                price = self.broker.last_price(t["symbol"])
                if price <= t["stop"]:
                    self.close(t, self.broker.market_sell(t["symbol"], t["qty"]), "stop (sécurité)")
                else:
                    self.store.update_trade(t["id"], stop_order_id=self.broker.place_stop(t["symbol"], t["qty"], t["stop"]))
