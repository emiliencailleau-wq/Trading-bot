"""Accès au marché pour plusieurs paires, avec un seul solde en USDC.

- SimAccount   : comptabilité simulée (soldes, ordres stop) commune au paper et au backtest.
- ReplayDesk   : rejoue l'historique (backtest) -> mêmes agents que le bot réel.
- PaperDesk    : cours réels publics via ccxt, ordres simulés, aucune clé API.
- LiveDesk     : vrais ordres via ccxt (OKX Europe en démo ou en réel). Le stop est un ordre
                 conditionnel posé SUR l'exchange : la position reste protégée si le PC s'éteint.
"""
from __future__ import annotations

import time

import pandas as pd

from crypto.broker import Fill, StopStatus, tf_ms, to_frame


class SimAccount:
    def __init__(self, quote: float, fee: float, slippage: float):
        self.quote, self.fee, self.slippage = quote, fee, slippage
        self.base: dict[str, float] = {}
        self.stops: dict[str, dict] = {}
        self._n = 0

    def _id(self) -> str:
        self._n += 1
        return f"sim-{self._n}"

    def free_quote(self) -> float:
        return self.quote

    def free_base(self, symbol: str) -> float:
        return self.base.get(symbol, 0.0)

    def amount(self, symbol: str, qty: float) -> float:
        return float(f"{qty:.6f}")

    def min_cost(self, symbol: str) -> float:
        return 5.0

    def _market(self, symbol: str, side: str, qty: float, ref: float) -> Fill:
        qty = self.amount(symbol, qty)
        price = ref * (1 + self.slippage) if side == "buy" else ref * (1 - self.slippage)
        if side == "buy":
            fee = qty * price * self.fee
            self.quote -= qty * price + fee
            self.base[symbol] = self.base.get(symbol, 0.0) + qty
        else:
            qty = min(qty, self.base.get(symbol, 0.0))
            fee = qty * price * self.fee
            self.quote += qty * price - fee
            self.base[symbol] = self.base.get(symbol, 0.0) - qty
        return Fill(price, qty, fee, self._id())

    def place_stop(self, symbol: str, qty: float, stop: float) -> str:
        oid = self._id()
        self.stops[oid] = {"symbol": symbol, "qty": self.amount(symbol, qty), "stop": stop, "state": "open", "fill": None}
        return oid

    def cancel(self, symbol: str, order_id: str) -> None:
        s = self.stops.get(order_id)
        if s and s["state"] == "open":
            s["state"] = "canceled"

    def stop_status(self, symbol: str, order_id: str) -> StopStatus:
        s = self.stops.get(order_id)
        if s is None:
            return StopStatus("canceled")
        return StopStatus(s["state"], s["fill"])

    def _trigger(self, symbol: str, open_: float, low: float) -> None:
        for s in self.stops.values():
            if s["symbol"] == symbol and s["state"] == "open" and low <= s["stop"]:
                ref = open_ if open_ <= s["stop"] else s["stop"]  # ouverture sous le stop : exécuté au pire prix
                s["fill"], s["state"] = self._market(symbol, "sell", s["qty"], ref), "closed"

    # sauvegarde de l'état simulé dans SQLite (paper)
    def dump(self) -> dict:
        stops = {k: {**v, "fill": v["fill"].__dict__ if v["fill"] else None} for k, v in self.stops.items()
                 if v["state"] == "open"}
        return {"quote": self.quote, "base": self.base, "stops": stops, "n": self._n}

    def restore(self, d: dict | None) -> None:
        if d:
            self.quote, self.base, self.stops, self._n = d["quote"], d["base"], d["stops"], d["n"]
            for s in self.stops.values():
                if isinstance(s["fill"], dict):
                    s["fill"] = Fill(**s["fill"])


class ReplayDesk(SimAccount):
    """Backtest : toutes les paires alignées sur le même index horaire."""

    def __init__(self, frames: dict[str, pd.DataFrame], capital: float, fee: float, slippage: float, tf: str = "1h"):
        super().__init__(capital, fee, slippage)
        self.frames, self.tf, self.i = frames, tf, 0
        self.index = next(iter(frames.values())).index
        self._arr = {s: (f["open"].to_numpy(), f["low"].to_numpy(), f["close"].to_numpy()) for s, f in frames.items()}

    def begin_bar(self, i: int) -> None:
        self.i = i
        for s, (o, lo, _) in self._arr.items():
            self._trigger(s, o[i], lo[i])

    def now_ms(self) -> int:
        return int(self.index[self.i].value // 10**6) + tf_ms(self.tf)

    def last_price(self, symbol: str) -> float:
        return float(self._arr[symbol][2][self.i])

    def market_buy(self, symbol: str, qty: float) -> Fill:
        return self._market(symbol, "buy", qty, self.last_price(symbol))

    def market_sell(self, symbol: str, qty: float) -> Fill:
        return self._market(symbol, "sell", qty, self.last_price(symbol))


class PaperDesk(SimAccount):
    """Paper trading : vrais cours publics, ordres simulés."""

    def __init__(self, exchange: str, symbols: list[str], capital: float, fee: float, slippage: float, tf: str = "1h"):
        import ccxt

        super().__init__(capital, fee, slippage)
        self.ex = getattr(ccxt, exchange)({"enableRateLimit": True})
        self.ex.load_markets()
        missing = [s for s in symbols if s not in self.ex.markets]
        if missing:
            raise SystemExit(f"Paires absentes sur {exchange} : {', '.join(missing)}")
        self.tf = tf
        self._checked: dict[str, int] = {}

    def now_ms(self) -> int:
        return self.ex.milliseconds()

    def candles(self, symbol: str, limit: int = 1000) -> pd.DataFrame:
        return fetch_candles(self.ex, symbol, self.tf, limit)

    def last_price(self, symbol: str) -> float:
        price = float(self.ex.fetch_ticker(symbol)["last"])
        since = self._checked.get(symbol, self.now_ms()) - 60_000
        lows = [c[3] for c in self.ex.fetch_ohlcv(symbol, "1m", since=since, limit=300)] or [price]
        self._trigger(symbol, price, min(min(lows), price))
        self._checked[symbol] = self.now_ms()
        return price

    def market_buy(self, symbol: str, qty: float) -> Fill:
        return self._market(symbol, "buy", qty, self.last_price(symbol))

    def market_sell(self, symbol: str, qty: float) -> Fill:
        return self._market(symbol, "sell", qty, self.last_price(symbol))


def fetch_candles(ex, symbol: str, tf: str, limit: int) -> pd.DataFrame:
    """Récupère `limit` bougies closes (plusieurs requêtes si l'exchange plafonne à 100/300)."""
    step = tf_ms(tf)
    since = ex.milliseconds() - (limit + 1) * step
    rows: list = []
    while True:
        batch = ex.fetch_ohlcv(symbol, tf, since=since, limit=300)
        if not batch:
            break
        rows += batch
        if len(batch) < 2 or batch[-1][0] + step >= ex.milliseconds():
            break
        since = batch[-1][0] + step
    rows = list({r[0]: r for r in rows}.values())
    rows.sort(key=lambda r: r[0])
    return to_frame(rows, tf, ex.milliseconds())


class LiveDesk:
    """Vrais ordres. mode demo = compte de démonstration OKX (faux argent, vrais carnets)."""

    def __init__(self, exchange: str, symbols: list[str], key: str, secret: str, password: str,
                 demo: bool, tf: str = "1h"):
        import ccxt

        self.ccxt = ccxt
        self.ex = getattr(ccxt, exchange)({"apiKey": key, "secret": secret, "password": password,
                                           "enableRateLimit": True, "options": {"defaultType": "spot"}})
        if demo:
            self.ex.set_sandbox_mode(True)
        self.ex.load_markets()
        missing = [s for s in symbols if s not in self.ex.markets]
        if missing:
            raise SystemExit(f"Paires absentes sur {exchange}{' (démo)' if demo else ''} : {', '.join(missing)}")
        self.tf = tf
        self.okx = "okx" in exchange
        self.quote = self.ex.markets[symbols[0]]["quote"]

    def now_ms(self) -> int:
        return self.ex.milliseconds()

    def candles(self, symbol: str, limit: int = 1000) -> pd.DataFrame:
        return fetch_candles(self.ex, symbol, self.tf, limit)

    def last_price(self, symbol: str) -> float:
        return float(self.ex.fetch_ticker(symbol)["last"])

    def free_quote(self) -> float:
        return float(self.ex.fetch_balance()["free"].get(self.quote, 0) or 0)

    def free_base(self, symbol: str) -> float:
        base = self.ex.markets[symbol]["base"]
        return float(self.ex.fetch_balance()["free"].get(base, 0) or 0)

    def amount(self, symbol: str, qty: float) -> float:
        return float(self.ex.amount_to_precision(symbol, qty))

    def min_cost(self, symbol: str) -> float:
        m = self.ex.markets[symbol]
        return float(((m.get("limits") or {}).get("cost") or {}).get("min") or 5.0)

    def _wait(self, order: dict, symbol: str) -> dict:
        for _ in range(30):
            if order.get("status") == "closed" and order.get("filled"):
                return order
            time.sleep(1)
            order = self.ex.fetch_order(order["id"], symbol)
        raise RuntimeError(f"ordre {order['id']} non exécuté après 30 s ({order.get('status')})")

    def _fill(self, o: dict, symbol: str, side: str) -> Fill:
        base = self.ex.markets[symbol]["base"]
        filled, avg = float(o["filled"]), float(o.get("average") or o.get("price") or 0)
        fee_q = fee_b = 0.0
        for f in o.get("fees") or ([o["fee"]] if o.get("fee") else []):
            if f and f.get("cost"):
                if f.get("currency") == base:
                    fee_b += abs(float(f["cost"]))
                else:
                    fee_q += abs(float(f["cost"]))
        net = filled - fee_b if side == "buy" else filled
        return Fill(avg, net, fee_q + fee_b * avg, str(o["id"]))

    def market_buy(self, symbol: str, qty: float) -> Fill:
        o = self.ex.create_order(symbol, "market", "buy", self.amount(symbol, qty), None,
                                 {"tgtCcy": "base_ccy"} if self.okx else {})
        return self._fill(self._wait(o, symbol), symbol, "buy")

    def market_sell(self, symbol: str, qty: float) -> Fill:
        qty = min(self.amount(symbol, qty), self.amount(symbol, self.free_base(symbol)))
        o = self.ex.create_order(symbol, "market", "sell", qty)
        return self._fill(self._wait(o, symbol), symbol, "sell")

    # ordres stop : sur OKX ce sont des ordres « conditionnels » (algo) au marché
    def _algo(self) -> dict:
        return {"trigger": True} if self.okx else {}

    def place_stop(self, symbol: str, qty: float, stop: float) -> str:
        stop = float(self.ex.price_to_precision(symbol, stop))
        params = {"stopLossPrice": stop}
        if self.okx:
            params["tdMode"] = "cash"  # compte spot sans marge
        o = self.ex.create_order(symbol, "market", "sell", self.amount(symbol, qty), None, params)
        return str(o["id"])

    def cancel(self, symbol: str, order_id: str) -> None:
        try:
            self.ex.cancel_order(order_id, symbol, self._algo())
        except (self.ccxt.OrderNotFound, self.ccxt.InvalidOrder):
            pass

    def stop_status(self, symbol: str, order_id: str) -> StopStatus:
        o = self.ex.fetch_order(order_id, symbol, self._algo())
        status = o.get("status")
        if status == "open":
            return StopStatus("open")
        if status == "closed":
            child = (o.get("info") or {}).get("ordId")
            if child:  # ordre au marché réellement exécuté par le stop
                return StopStatus("closed", self._fill(self.ex.fetch_order(child, symbol), symbol, "sell"))
            if o.get("filled"):
                return StopStatus("closed", self._fill(o, symbol, "sell"))
            price = float(o.get("stopLossPrice") or o.get("triggerPrice") or self.last_price(symbol))
            return StopStatus("closed", Fill(price, float(o.get("amount") or 0), 0.0, order_id))
        return StopStatus("canceled")
