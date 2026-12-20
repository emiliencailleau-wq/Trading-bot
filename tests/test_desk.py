"""Tests de la salle de marché à 4 agents (sans réseau)."""
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from desk.agents.news import AssetView, Headline, NewsAnalyst, NewsBrief, parse_rss, score_title
from desk.agents.strategist import Proposal, Strategist
from desk.agents.supervisor import Context, Supervisor
from desk.broker import ReplayDesk
from desk.config import DeskConfig, NewsParams
from desk.journal import Journal
from desk.market import signals
from desk.room import TradingRoom
from desk.store import Store

NOW = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)


def row(**kw):
    base = dict(close=100.0, atr=1.0, breakout=True, trend_up=True, trend_down=False, vol_ratio=2.0, highest=99.0)
    base.update(kw)
    return pd.Series(base)


# ------------------------------------------------------------------ Analyste actus
def test_lexique_et_risque_evenement():
    assert score_title("Exchange hacked, $200M in ether drained") <= -0.9
    assert score_title("Fed cuts rates, stocks rally to record high") > 0.5
    assert score_title("Software firm moves toward AI") == 0  # « war » dans « toward » ne compte pas
    n = NewsAnalyst(NewsParams(), Journal(quiet=True), ["BTC/USDC", "ETH/USDC"])
    heads = [Headline(NOW - timedelta(hours=1), "X", "Major exchange hacked, ether drained"),
             Headline(NOW - timedelta(hours=2), "Y", "Bitcoin rallies as inflows surge")]
    b = n.analyse(heads, NOW, None)
    assert b.view("ETH/USDC").risk == "élevé"
    assert b.view("BTC/USDC").score > 0


def test_rss():
    xml = """<rss><channel><item><title>Bitcoin plunges 10%</title>
    <pubDate>Sun, 20 Dec 2026 10:00:00 GMT</pubDate></item></channel></rss>"""
    h = parse_rss(xml, "Test")
    assert len(h) == 1 and h[0].ts.hour == 10 and h[0].title.startswith("Bitcoin")


def test_titres_anciens_ignores():
    n = NewsAnalyst(NewsParams(), Journal(quiet=True), ["BTC/USDC"])
    b = n.analyse([Headline(NOW - timedelta(days=3), "X", "Bitcoin crash, exchange hacked")], NOW, None)
    assert b.view("BTC/USDC").score == 0 and b.view("BTC/USDC").risk == "normal"


# ------------------------------------------------------------------ Stratège
def test_strategiste():
    s, cfg = Strategist(DeskConfig()), DeskConfig()
    p = s.propose("BTC/USDC", row(), None, AssetView())
    assert p.action == "BUY" and p.stop == pytest.approx(100 - cfg.strategy.trail_atr)
    assert s.propose("BTC/USDC", row(trend_up=False), None, AssetView()).action == "HOLD"
    assert s.propose("BTC/USDC", row(), None, AssetView(score=-0.6)).action == "HOLD"       # actus bloquent
    assert s.propose("BTC/USDC", row(), None, AssetView(score=-0.2)).size_mult == 0.5       # demi-taille
    assert s.propose("BTC/USDC", row(), None, AssetView(risk="élevé")).action == "HOLD"
    assert s.propose("BTC/USDC", row(), None, AssetView(), blackout="Fed").action == "HOLD"
    pos = {"stop": 90.0}
    assert s.propose("BTC/USDC", row(trend_down=True), pos, AssetView()).action == "SELL"
    m = s.propose("BTC/USDC", row(close=110), pos, AssetView())
    assert m.action == "MOVE_STOP" and m.stop == pytest.approx(102)
    tight = s.propose("BTC/USDC", row(close=110), pos, AssetView(risk="élevé"))
    assert tight.stop == pytest.approx(106)  # stop resserré à 4 ATR


# ------------------------------------------------------------------ Superviseur
def test_superviseur_veto():
    sup = Supervisor(DeskConfig(), Journal(quiet=True))
    buy = Proposal("BTC/USDC", "BUY", 100, stop=92)
    ok = Context(500, 500, 0, 0.0, 0, False, 5)
    assert sup.review(buy, ok)[0]
    assert not sup.review(buy, Context(500, 500, 0, 0, 0, True, 5))[0]          # pause
    assert not sup.review(buy, Context(480, 500, 0, 0, 0, False, 5))[0]        # -4 % sur la journée
    assert not sup.review(buy, Context(500, 500, 3, 0.5, 0, False, 5))[0]      # 3 positions
    assert not sup.review(buy, Context(500, 500, 0, 0, 6, False, 5))[0]        # trop de trades
    assert not sup.review(buy, Context(500, 500, 0, 0, 0, False, 200))[0]      # données périmées
    assert not sup.review(Proposal("BTC/USDC", "BUY", 100, stop=99), ok)[0]    # stop trop proche vs frais
    assert sup.review(Proposal("BTC/USDC", "SELL", 100), Context(1, 500, 3, 1, 99, True, 999))[0]
    assert sup.check_drawdown(370, False) and not sup.check_drawdown(400, False)


# ------------------------------------------------------------------ marché : pas de regard vers le futur
def synthetic(n=1500, seed=1):
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2025-01-01", periods=n, freq="1h", tz="UTC")
    c = 100 * np.exp(np.cumsum(rng.normal(0.0004, 0.01, n)))
    o = np.r_[c[0], c[:-1]]
    return pd.DataFrame({"open": o, "high": np.maximum(o, c) * 1.003, "low": np.minimum(o, c) * 0.997,
                         "close": c, "volume": rng.uniform(50, 150, n) * (1 + 2 * (rng.random(n) > 0.95))}, index=idx)


def test_signaux_sans_lookahead():
    df, p = synthetic(), DeskConfig().strategy
    full = signals(df, p)
    for cut in (900, 1100, 1333, 1499):
        part = signals(df.iloc[: cut + 1], p).iloc[-1]
        f = full.iloc[cut]
        for col in ("breakout", "trend_up", "trend_down"):
            assert bool(part[col]) == bool(f[col]), (cut, col)
        assert part["atr"] == pytest.approx(f["atr"])


# ------------------------------------------------------------------ salle complète
def test_salle_comptabilite_coherente():
    cfg = DeskConfig()
    df = synthetic(3000, seed=7)
    sig = signals(df, cfg.strategy)
    broker = ReplayDesk({"BTC/USDC": sig}, cfg.risk.capital, cfg.risk.taker_fee, cfg.risk.slippage)
    store = Store(":memory:")
    room = TradingRoom(cfg, broker, store, Journal(quiet=True))
    rows = list(sig.itertuples(index=False))
    for i in range(900, len(sig)):
        broker.begin_bar(i)
        room.on_tick()
        room.on_bar("BTC/USDC", pd.Series(rows[i], index=sig.columns), int(sig.index[i].value // 10**6))
        # le capital vu par la salle = l'argent réellement sur le compte simulé
        cash = broker.quote + broker.base.get("BTC/USDC", 0) * broker.last_price("BTC/USDC")
        assert room.equity() == pytest.approx(cash, rel=1e-6, abs=1e-6)
    assert len(store.closed_trades()) > 0
    for t in store.closed_trades():
        assert abs(t["qty"] * (t["entry_price"] - t["initial_stop"])) <= cfg.risk.capital * 0.02  # risque ~1 %


# ------------------------------------------------------------------ ordres OKX (sans réseau)
def test_ordres_okx_demo(monkeypatch):
    import json

    import ccxt

    from desk.broker import LiveDesk

    market = {"id": "BTC-USDC", "symbol": "BTC/USDC", "base": "BTC", "quote": "USDC", "baseId": "BTC",
              "quoteId": "USDC", "type": "spot", "spot": True, "active": True, "contract": False, "margin": False,
              "precision": {"amount": 1e-8, "price": 0.1}, "limits": {"amount": {"min": 1e-5}, "cost": {"min": 1}},
              "info": {"instType": "SPOT"}}
    monkeypatch.setattr(ccxt.myokx, "load_markets", lambda self, *a, **k: self.set_markets([market]))
    d = LiveDesk("myokx", ["BTC/USDC"], "k", "s", "p", demo=True)
    calls = []

    def fake(path, api="public", method="GET", params={}, headers=None, body=None, config={}):
        req = d.ex.sign(path, api, method, params)
        calls.append((req["url"], json.loads(req["body"]) if req.get("body") else None))
        if "algo" in path:
            return {"code": "0", "data": [{"algoId": "A1", "sCode": "0", "state": "live", "instId": "BTC-USDC",
                                           "ordType": "conditional"}]}
        return {"code": "0", "data": [{"ordId": "O1", "sCode": "0"}]}

    d.ex.request = fake
    assert d.ex.headers.get("x-simulated-trading") == "1"   # compte démo
    assert d.place_stop("BTC/USDC", 0.001, 80000) == "A1"
    url, body = calls[-1]
    assert url.endswith("/trade/order-algo") and "eea.okx.com" in url
    assert body["ordType"] == "conditional" and body["slOrdPx"] == "-1" and body["tdMode"] == "cash"
    assert d.stop_status("BTC/USDC", "A1").state == "open"
    d.cancel("BTC/USDC", "A1")
    assert calls[-1][0].endswith("/trade/cancel-algos")
