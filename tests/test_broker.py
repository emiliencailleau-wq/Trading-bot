"""CcxtBroker testé avec un faux exchange (aucun accès réseau)."""
import pandas as pd

from crypto.broker import CcxtBroker, PaperBroker, tf_ms, to_frame


class FakeEx:
    def __init__(self):
        self.orders, self.created = {}, []

    def milliseconds(self):
        return 1_700_000_000_000

    def amount_to_precision(self, s, q):
        return f"{q:.5f}"

    def price_to_precision(self, s, p):
        return f"{p:.2f}"

    def create_order(self, symbol, type_, side, amount, price=None, params=None):
        oid = str(len(self.created) + 1)
        self.created.append((type_, side, float(amount), price, params or {}))
        if type_ == "market":
            o = {"id": oid, "status": "closed", "filled": float(amount), "average": 100.0, "price": None,
                 "fees": [{"currency": "BTC" if side == "buy" else "USDC",
                           "cost": float(amount) * 0.001 if side == "buy" else 0.26}]}
        else:
            o = {"id": oid, "status": "open", "filled": 0, "price": price}
        self.orders[oid] = o
        return o

    def fetch_order(self, oid, symbol):
        return self.orders[oid]

    def fetch_balance(self):
        return {"free": {"USDC": 1000.0, "BTC": 0.9990}}

    def cancel_order(self, oid, symbol):
        self.orders[oid]["status"] = "canceled"


def _broker():
    b = CcxtBroker.__new__(CcxtBroker)
    b.ex, b.symbol, b.tf, b.offset = FakeEx(), "BTC/USDC", "4h", 0.005
    b.base, b.quote, b.min_amount, b.min_cost = "BTC", "USDC", 0, 0
    import ccxt
    b.ccxt = ccxt
    return b


def test_achat_frais_en_btc_deduits_de_la_quantite():
    b = _broker()
    f = b.market_buy(1.0)
    assert f.qty == 0.999 and abs(f.fee - 0.1) < 1e-9  # 0.001 BTC * 100


def test_stop_est_un_stop_limit_sous_le_declenchement():
    b = _broker()
    oid = b.place_stop(0.999, 95.0)
    type_, side, amount, price, params = b.ex.created[-1]
    assert (type_, side, params["stopLossPrice"]) == ("limit", "sell", 95.0)
    assert price == 94.53  # 0,5 % sous le stop
    assert b.stop_status(oid).state == "open"
    b.ex.orders[oid].update(status="closed", filled=0.999, average=94.9, fees=[])
    st = b.stop_status(oid)
    assert st.state == "closed" and st.fill.price == 94.9


def test_vente_limitee_au_solde_disponible():
    b = _broker()
    b.market_sell(1.5)
    assert b.ex.created[-1][2] == 0.999


def test_seules_les_bougies_closes_sont_gardees():
    step = tf_ms("4h")
    now = 10 * step + 5
    rows = [[i * step, 1, 2, 0.5, 1.5, 10] for i in range(11)]  # la 11e (i=10) est en cours
    df = to_frame(rows, "4h", now)
    assert len(df) == 10


def test_paper_sauvegarde_et_restaure_ses_stops():
    p = PaperBroker.__new__(PaperBroker)
    from crypto.broker import _SimOrders
    _SimOrders.__init__(p, 500, 0.0026, 0.0005)
    p._market("buy", 0.002, 100_000)
    oid = p.place_stop(0.002, 95_000)
    p._trigger_stops(94_000, 94_000)
    d = p.dump()
    import json
    d = json.loads(json.dumps(d))
    q = PaperBroker.__new__(PaperBroker)
    _SimOrders.__init__(q, 0, 0.0026, 0.0005)
    q.restore(d)
    st = q.stop_status(oid)
    assert st.state == "closed" and st.fill.price < 95_000 and q.base == 0
