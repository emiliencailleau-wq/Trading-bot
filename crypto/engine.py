"""Moteur de décision du bot : mêmes règles que crypto/backtest.py, appliquées en temps réel.

- on_tick()          : toutes les ~30 s. Stop exécuté ? objectif atteint ? coupe-circuit ?
- on_candles(df)     : à chaque nouvelle bougie clôturée. Sortie de tendance, stop suiveur, entrée.
- reconcile()        : au démarrage, vérifie que l'exchange correspond à la base SQLite.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

import pandas as pd

from .broker import Fill, tf_ms
from .config import BotConfig
from .storage import Store
from .strategy import indicators

log = logging.getLogger("bot")


def _iso(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat(timespec="seconds")


class Engine:
    def __init__(self, cfg: BotConfig, broker, store: Store, notify=lambda msg: None):
        self.cfg, self.broker, self.store, self.notify = cfg, broker, store, notify
        self.strat, self.risk = cfg.strategy, cfg.risk
        self.tf = tf_ms(cfg.timeframe)

    # ------------------------------------------------------------------ état
    @property
    def paused(self) -> bool:
        return bool(self.store.get("paused", False))

    def set_paused(self, value: bool, why: str = "") -> None:
        self.store.set("paused", value)
        msg = ("⏸️ Bot en PAUSE : " + why) if value else "▶️ Bot relancé : nouvelles entrées autorisées."
        self._event("warning" if value else "info", msg)

    def _event(self, level: str, msg: str) -> None:
        getattr(log, level if level != "trade" else "info")(msg)
        self.store.log(level, msg)
        self.notify(msg)

    def equity(self, price: float | None = None) -> float:
        eq = self.cfg.capital + self.store.realized_pnl()
        t = self.store.open_trade()
        if t:
            price = price if price is not None else self.broker.last_price()
            eq += t["qty"] * price - t["qty"] * t["entry_price"] - t["fees"]
        return eq

    # ------------------------------------------------------------------ positions
    def _open(self, row: pd.Series, candle_ts: int) -> None:
        price = self.broker.last_price()
        atr = float(row["atr"])
        est_stop = price - self.strat.sl_atr * atr
        capital = self.cfg.capital + self.store.realized_pnl()
        cash = min(capital, self.broker.free_quote())
        qty = min(capital * self.risk.risk_per_trade / (price - est_stop),
                  self.risk.max_cash_fraction * cash / price)
        qty = self.broker.amount(qty)
        if qty <= 0 or qty < self.broker.min_amount or qty * price < self.broker.min_cost:
            self._event("warning", f"Signal d'achat ignoré : taille {qty} trop petite (minimum de l'exchange).")
            return
        if self.cfg.dry_run:
            self._event("trade", f"[DRY RUN] J'achèterais {qty} {self.cfg.symbol} vers {price:,.2f}, stop {est_stop:,.2f}")
            return
        fill = self.broker.market_buy(qty)
        stop = fill.price - self.strat.sl_atr * atr
        target = fill.price + self.strat.tp_atr * atr if self.strat.tp_atr else None
        stop_id = self.broker.place_stop(fill.qty, stop)
        self.store.insert_trade(symbol=self.cfg.symbol, entry_time=_iso(candle_ts + self.tf), entry_price=fill.price,
                                qty=fill.qty, initial_stop=stop, stop=stop, target=target, fees=fill.fee,
                                entry_order_id=fill.order_id, stop_order_id=stop_id)
        risk_eur = fill.qty * (fill.price - stop)
        self._event("trade", f"🟢 ACHAT {fill.qty} {self.cfg.symbol} à {fill.price:,.2f} "
                             f"({fill.qty * fill.price:,.2f} {self.cfg.symbol.split('/')[1]}). Stop {stop:,.2f}"
                             + (f", objectif {target:,.2f}" if target else ", stop suiveur")
                             + f". Risque {risk_eur:,.2f}.")

    def _close(self, t: dict, fill: Fill, reason: str, when_ms: int) -> None:
        fees = t["fees"] + fill.fee
        pnl = fill.qty * fill.price - t["qty"] * t["entry_price"] - fees
        risk_cash = t["qty"] * (t["entry_price"] - t["initial_stop"])
        r = pnl / risk_cash if risk_cash > 0 else 0.0
        self.store.update_trade(t["id"], exit_time=_iso(when_ms), exit_price=fill.price, reason=reason,
                                fees=fees, pnl=pnl, r_multiple=r)
        emoji = "✅" if pnl > 0 else "🔴"
        self._event("trade", f"{emoji} VENTE ({reason}) {fill.qty} {self.cfg.symbol} à {fill.price:,.2f}. "
                             f"Résultat {pnl:+,.2f} ({r:+.2f} R). Capital {self.equity():,.2f}.")
        if reason.startswith("stop"):
            exit_candle = (when_ms - 1) // self.tf * self.tf
            self.store.set("allow_from_ms", exit_candle + self.strat.cooldown_bars * self.tf)
        self._check_drawdown()

    def _sell_now(self, t: dict, reason: str) -> None:
        self.broker.cancel(t["stop_order_id"])
        st = self.broker.stop_status(t["stop_order_id"])
        if st.state == "closed":  # le stop est parti entre-temps
            self._close(t, st.fill, "stop", self.broker.now_ms())
            return
        self._close(t, self.broker.market_sell(t["qty"]), reason, self.broker.now_ms())

    def _check_drawdown(self, price: float | None = None) -> None:
        floor = self.cfg.capital * (1 - self.cfg.max_drawdown)
        eq = self.equity(price)
        if eq <= floor and not self.paused:
            self.set_paused(True, f"capital {eq:,.2f} ≤ {floor:,.2f} (-{self.cfg.max_drawdown:.0%}). "
                                  "Aucune vente forcée ; la position éventuelle garde son stop. "
                                  "Envoie /resume pour relancer.")

    # ------------------------------------------------------------------ boucles
    def on_tick(self) -> None:
        t = self.store.open_trade()
        if not t:
            return
        st = self.broker.stop_status(t["stop_order_id"])
        if st.state == "closed":
            self._close(t, st.fill, "stop", self.broker.now_ms())
            return
        if st.state == "canceled":
            if st.fill:  # stop-limit partiellement exécuté puis annulé : on vend le reste
                self._event("warning", "Stop partiellement exécuté, vente du reste au marché.")
            self._event("error", "⚠️ Ordre stop absent sur l'exchange : vente de sécurité au marché.")
            self._close(t, self.broker.market_sell(t["qty"]), "stop (sécurité)", self.broker.now_ms())
            return
        price = self.broker.last_price()
        if t["target"] and price >= t["target"]:
            self._sell_now(t, "objectif")
        elif price < t["stop"] * (1 - 2 * self.cfg.stop_limit_offset):
            # le stop-limit a été sauté (krach rapide) : on sort au marché
            self._event("warning", "Cours sous la limite du stop : sortie au marché.")
            self._sell_now(t, "stop (urgence)")
        else:
            self._check_drawdown(price)

    def on_candles(self, candles: pd.DataFrame) -> None:
        if len(candles) < self.strat.ema_trend + 2:
            raise RuntimeError(f"historique insuffisant : {len(candles)} bougies")
        d = indicators(candles, self.strat)
        row = d.iloc[-1]
        ts = int(d.index[-1].value // 10**6)
        if ts <= self.store.get("last_candle_ms", 0):
            return
        log.info("bougie %s close %.2f | EMA20 %.0f EMA50 %.0f EMA200 %.0f | ADX %.1f RSI %.1f ATR %.0f | signal d'achat : %s",
                 d.index[-1].strftime("%d/%m %Hh"), row["close"], row["ema_fast"], row["ema_slow"], row["ema_trend"],
                 row["adx"], row["rsi"], row["atr"], "OUI" if row["entry_signal"] else "non")
        t = self.store.open_trade()
        if t and row["trend_exit"]:
            self._sell_now(t, "tendance")
        elif t and self.strat.trail_atr:
            new_stop = max(t["stop"], float(row["close"]) - self.strat.trail_atr * float(row["atr"]))
            if new_stop > t["stop"] * 1.0005:  # on ne déplace pas le stop pour des centimes
                if not self.cfg.dry_run:
                    self.broker.cancel(t["stop_order_id"])
                    st = self.broker.stop_status(t["stop_order_id"])
                    if st.state == "closed":
                        self._close(t, st.fill, "stop", self.broker.now_ms())
                    else:
                        oid = self.broker.place_stop(t["qty"], new_stop)
                        self.store.update_trade(t["id"], stop=new_stop, stop_order_id=oid)
                        log.info("stop suiveur remonté à %.2f", new_stop)
        elif not t and row["entry_signal"]:
            if self.paused:
                self._event("info", "Signal d'achat ignoré : bot en pause.")
            elif ts < self.store.get("allow_from_ms", 0):
                log.info("signal ignoré : cooldown après stop")
            else:
                self._open(row, ts)
        self.store.set("last_candle_ms", ts)
        price = float(row["close"])
        self.store.record_equity(_iso(ts + self.tf), self.equity(price), price)

    def reconcile(self) -> None:
        """Au démarrage : le stop de la position ouverte existe-t-il toujours ?"""
        t = self.store.open_trade()
        if not t:
            log.info("démarrage : aucune position ouverte")
            return
        st = self.broker.stop_status(t["stop_order_id"])
        if st.state == "open":
            log.info("démarrage : position %.6f, stop %.2f en place", t["qty"], t["stop"])
        elif st.state == "closed":
            self._close(t, st.fill, "stop", self.broker.now_ms())
        else:
            oid = self.broker.place_stop(t["qty"], t["stop"])
            self.store.update_trade(t["id"], stop_order_id=oid)
            self._event("warning", f"Démarrage : stop manquant, reposé à {t['stop']:,.2f}.")

    def status(self) -> str:
        price = self.broker.last_price()
        t = self.store.open_trade()
        closed = self.store.closed_trades()
        lines = [f"📊 {self.cfg.symbol} {price:,.2f} | capital {self.equity(price):,.2f} "
                 f"(départ {self.cfg.capital:,.2f}) | {len(closed)} trades clos"
                 + (" | ⏸️ PAUSE" if self.paused else "")]
        if t:
            pnl = t["qty"] * (price - t["entry_price"])
            lines.append(f"Position {t['qty']} depuis {t['entry_time'][:16]} à {t['entry_price']:,.2f}, "
                         f"latent {pnl:+,.2f}, stop {t['stop']:,.2f}")
        else:
            lines.append("Aucune position.")
        return "\n".join(lines)
