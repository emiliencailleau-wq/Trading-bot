"""Accès à l'exchange.

- CcxtBroker   : vrais ordres via ccxt (Binance Testnet, ou compte réel Kraken/Binance).
- PaperBroker  : cours réels publics (aucune clé API), ordres simulés localement.
- ReplayBroker : rejoue un historique de bougies (tests : le bot doit refaire le backtest).

Le Stop-Loss est toujours un ordre posé sur l'exchange (stop-limit) pour protéger la
position même si le bot est arrêté. Le Take-Profit éventuel est surveillé par le bot.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

import pandas as pd


@dataclass
class Fill:
    price: float        # prix moyen d'exécution
    qty: float          # quantité de base nette reçue / vendue
    fee: float          # frais en monnaie de cotation (USDC)
    order_id: str = ""


@dataclass
class StopStatus:
    state: str          # open | closed | canceled
    fill: Fill | None = None


def tf_ms(tf: str) -> int:
    return int(pd.Timedelta(tf).total_seconds() * 1000)


def to_frame(ohlcv: list, tf: str, now_ms: int) -> pd.DataFrame:
    """Bougies ccxt -> DataFrame, en ne gardant que les bougies clôturées."""
    df = pd.DataFrame(ohlcv, columns=["timestamp", "open", "high", "low", "close", "volume"])
    df = df[df["timestamp"] + tf_ms(tf) <= now_ms]
    df.index = pd.to_datetime(df.pop("timestamp"), unit="ms", utc=True)
    return df.astype(float)


# --------------------------------------------------------------------------- ccxt réel
class CcxtBroker:
    def __init__(self, exchange: str, symbol: str, timeframe: str, api_key: str = "", secret: str = "",
                 testnet: bool = True, stop_limit_offset: float = 0.005):
        import ccxt

        self.ccxt = ccxt
        self.ex = getattr(ccxt, exchange)({"apiKey": api_key, "secret": secret, "enableRateLimit": True})
        if testnet:
            if not self.ex.has.get("sandbox"):
                raise SystemExit(f"{exchange} n'a pas de testnet : utilise EXCHANGE=binance pour le Testnet, "
                                 "ou MODE=paper pour simuler sur les cours réels de Kraken.")
            self.ex.set_sandbox_mode(True)
        self.symbol, self.tf, self.offset = symbol, timeframe, stop_limit_offset
        self.ex.load_markets()
        if symbol not in self.ex.markets:
            raise SystemExit(f"La paire {symbol} n'existe pas sur {exchange}{' testnet' if testnet else ''}.")
        m = self.ex.markets[symbol]
        self.base, self.quote = m["base"], m["quote"]
        self.min_amount = (m.get("limits", {}).get("amount", {}) or {}).get("min") or 0
        self.min_cost = (m.get("limits", {}).get("cost", {}) or {}).get("min") or 0

    def now_ms(self) -> int:
        return self.ex.milliseconds()

    def candles(self, limit: int = 720) -> pd.DataFrame:
        return to_frame(self.ex.fetch_ohlcv(self.symbol, self.tf, limit=limit), self.tf, self.now_ms())

    def last_price(self) -> float:
        return float(self.ex.fetch_ticker(self.symbol)["last"])

    def free_quote(self) -> float:
        return float(self.ex.fetch_balance()["free"].get(self.quote, 0) or 0)

    def free_base(self) -> float:
        return float(self.ex.fetch_balance()["free"].get(self.base, 0) or 0)

    def amount(self, qty: float) -> float:
        return float(self.ex.amount_to_precision(self.symbol, qty))

    def _wait_filled(self, order: dict) -> dict:
        for _ in range(30):
            if order.get("status") == "closed" and order.get("filled"):
                return order
            time.sleep(1)
            order = self.ex.fetch_order(order["id"], self.symbol)
        raise RuntimeError(f"ordre {order['id']} non exécuté après 30 s : {order.get('status')}")

    def _fill(self, order: dict, side: str) -> Fill:
        filled, avg = float(order["filled"]), float(order.get("average") or order["price"])
        fee_quote, fee_base = 0.0, 0.0
        for f in order.get("fees") or ([order["fee"]] if order.get("fee") else []):
            if not f or not f.get("cost"):
                continue
            if f.get("currency") == self.base:
                fee_base += float(f["cost"])
            elif f.get("currency") == self.quote:
                fee_quote += float(f["cost"])
            # frais payés dans un autre actif (BNB...) : ignorés côté capital
        net = filled - fee_base if side == "buy" else filled
        return Fill(avg, net, fee_quote + fee_base * avg, order["id"])

    def market_buy(self, qty: float) -> Fill:
        o = self.ex.create_order(self.symbol, "market", "buy", self.amount(qty))
        return self._fill(self._wait_filled(o), "buy")

    def market_sell(self, qty: float) -> Fill:
        qty = min(self.amount(qty), self.amount(self.free_base()))
        o = self.ex.create_order(self.symbol, "market", "sell", qty)
        return self._fill(self._wait_filled(o), "sell")

    def place_stop(self, qty: float, stop: float) -> str:
        limit = float(self.ex.price_to_precision(self.symbol, stop * (1 - self.offset)))
        stop = float(self.ex.price_to_precision(self.symbol, stop))
        o = self.ex.create_order(self.symbol, "limit", "sell", self.amount(qty), limit, {"stopLossPrice": stop})
        return str(o["id"])

    def cancel(self, order_id: str) -> None:
        try:
            self.ex.cancel_order(order_id, self.symbol)
        except self.ccxt.OrderNotFound:
            pass

    def stop_status(self, order_id: str) -> StopStatus:
        o = self.ex.fetch_order(order_id, self.symbol)
        if o["status"] == "closed":
            return StopStatus("closed", self._fill(o, "sell"))
        if o["status"] in ("canceled", "expired", "rejected"):
            return StopStatus("canceled", self._fill(o, "sell") if o.get("filled") else None)
        return StopStatus("open")


# --------------------------------------------------------------------- ordres simulés
class _SimOrders:
    """Comptabilité d'un compte simulé : solde USDC/BTC et ordres stop en attente."""

    def __init__(self, quote: float, taker_fee: float, slippage: float):
        self.quote, self.base = quote, 0.0
        self.taker_fee, self.slippage = taker_fee, slippage
        self.stops: dict[str, dict] = {}
        self._n = 0
        self.min_amount = self.min_cost = 0

    def _id(self) -> str:
        self._n += 1
        return f"sim-{self._n}"

    def free_quote(self) -> float:
        return self.quote

    def free_base(self) -> float:
        return self.base

    def amount(self, qty: float) -> float:
        return float(f"{qty:.6f}")

    def _market(self, side: str, qty: float, ref: float) -> Fill:
        qty = self.amount(qty)
        price = ref * (1 + self.slippage) if side == "buy" else ref * (1 - self.slippage)
        fee = qty * price * self.taker_fee
        if side == "buy":
            self.quote -= qty * price + fee
            self.base += qty
        else:
            qty = min(qty, self.base)
            self.quote += qty * price - fee
            self.base -= qty
        return Fill(price, qty, fee, self._id())

    def place_stop(self, qty: float, stop: float) -> str:
        oid = self._id()
        self.stops[oid] = {"qty": self.amount(qty), "stop": stop, "state": "open", "fill": None}
        return oid

    def cancel(self, order_id: str) -> None:
        if order_id in self.stops and self.stops[order_id]["state"] == "open":
            self.stops[order_id]["state"] = "canceled"

    def stop_status(self, order_id: str) -> StopStatus:
        s = self.stops.get(order_id)
        if s is None:
            return StopStatus("canceled")
        return StopStatus(s["state"], s["fill"])

    def _trigger_stops(self, open_: float, low: float) -> None:
        for s in self.stops.values():
            if s["state"] == "open" and low <= s["stop"]:
                ref = open_ if open_ <= s["stop"] else s["stop"]
                s["fill"], s["state"] = self._market("sell", s["qty"], ref), "closed"


class PaperBroker(_SimOrders):
    """Paper trading sur les cours réels (données publiques, pas de clé API)."""

    def __init__(self, exchange: str, symbol: str, timeframe: str, capital: float, taker_fee: float, slippage: float):
        import ccxt

        super().__init__(capital, taker_fee, slippage)
        self.ex = getattr(ccxt, exchange)({"enableRateLimit": True})
        self.symbol, self.tf = symbol, timeframe
        self.ex.load_markets()
        if symbol not in self.ex.markets:
            raise SystemExit(f"La paire {symbol} n'existe pas sur {exchange}.")
        self._last_check = self.now_ms()

    def now_ms(self) -> int:
        return self.ex.milliseconds()

    def candles(self, limit: int = 720) -> pd.DataFrame:
        return to_frame(self.ex.fetch_ohlcv(self.symbol, self.tf, limit=limit), self.tf, self.now_ms())

    def last_price(self) -> float:
        price = float(self.ex.fetch_ticker(self.symbol)["last"])
        # plus bas atteint depuis le dernier contrôle, via les bougies 1 minute
        since = self._last_check - 60_000
        lows = [c[3] for c in self.ex.fetch_ohlcv(self.symbol, "1m", since=since, limit=500)] or [price]
        self._trigger_stops(price, min(min(lows), price))
        self._last_check = self.now_ms()
        return price

    def market_buy(self, qty: float) -> Fill:
        return self._market("buy", qty, self.last_price())

    def market_sell(self, qty: float) -> Fill:
        return self._market("sell", qty, self.last_price())

    # l'état simulé (soldes, stops) est sauvegardé par le moteur dans SQLite
    def dump(self) -> dict:
        stops = {k: {**v, "fill": v["fill"].__dict__ if v["fill"] else None} for k, v in self.stops.items()}
        return {"quote": self.quote, "base": self.base, "stops": stops, "n": self._n}

    def restore(self, d: dict | None) -> None:
        if d:
            self.quote, self.base, self.stops, self._n = d["quote"], d["base"], d["stops"], d["n"]
            for s in self.stops.values():
                if isinstance(s["fill"], dict):
                    s["fill"] = Fill(**s["fill"])


class ReplayBroker(_SimOrders):
    """Rejoue des bougies : begin_bar(i) traite les stops pendant la bougie i,
    la bougie i est ensuite considérée close et les ordres au marché s'exécutent à sa clôture."""

    def __init__(self, df: pd.DataFrame, timeframe: str, capital: float, taker_fee: float, slippage: float):
        super().__init__(capital, taker_fee, slippage)
        self.df, self.tf, self.i = df, timeframe, 0

    def begin_bar(self, i: int) -> None:
        self.i = i
        self._trigger_stops(self.df["open"].iloc[i], self.df["low"].iloc[i])

    def now_ms(self) -> int:
        return int(self.df.index[self.i].value // 10**6) + tf_ms(self.tf)

    def candles(self, limit: int = 720) -> pd.DataFrame:
        return self.df.iloc[max(0, self.i + 1 - limit): self.i + 1]

    def last_price(self) -> float:
        return float(self.df["close"].iloc[self.i])

    def market_buy(self, qty: float) -> Fill:
        return self._market("buy", qty, self.last_price())

    def market_sell(self, qty: float) -> Fill:
        return self._market("sell", qty, self.last_price())
