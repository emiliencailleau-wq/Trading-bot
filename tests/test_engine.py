import pandas as pd
import pytest

from crypto.backtest import RiskConfig, run
from crypto.broker import ReplayBroker
from crypto.config import BotConfig
from crypto.engine import Engine
from crypto.replay import replay
from crypto.storage import Store
from crypto.strategy import StrategyConfig
from tests.test_crypto import _random_ohlc


def _match(strat, seed):
    df = _random_ohlc(2000, seed)
    risk = RiskConfig()
    bot = pd.DataFrame(replay(df, strat, risk, start=201, window=2000))
    bt = pd.DataFrame([t.__dict__ for t in run(df, strat, risk, start=df.index[201]).trades])
    return bot, bt


@pytest.mark.parametrize("seed", [1, 2])
def test_bot_reproduit_le_backtest_stop_suiveur(seed):
    bot, bt = _match(StrategyConfig(tp_atr=None, trail_atr=3.0), seed)
    assert len(bot) == len(bt) >= 3
    assert list(pd.to_datetime(bot.entry_time)) == list(bt.entry_time)
    assert bot.pnl.sum() == pytest.approx(bt.pnl.sum(), rel=0.02, abs=1.0)


def test_bot_reproduit_le_backtest_v1_entrees():
    bot, bt = _match(StrategyConfig(), 4)
    # les entrées et les stops sont identiques ; le TP est surveillé par le bot au cours
    # de clôture (et non au plus haut de bougie) : seules les sorties « objectif » diffèrent
    assert len(bot) >= 3
    common = set(pd.to_datetime(bot.entry_time)) & set(bt.entry_time)
    assert len(common) >= 0.8 * max(len(bot), len(bt))


def _engine(df, strat=None, **cfg_kw):
    strat = strat or StrategyConfig(tp_atr=None, trail_atr=3.0)
    risk = RiskConfig()
    cfg = BotConfig(capital=500, strategy=strat, risk=risk, **cfg_kw)
    broker = ReplayBroker(df, "4h", 500, risk.taker_fee, risk.slippage)
    store = Store(":memory:")
    msgs = []
    return Engine(cfg, broker, store, msgs.append), broker, store, msgs


def _run_until_trade(eng, broker, store, df):
    for i in range(201, len(df)):
        broker.begin_bar(i)
        eng.on_tick()
        eng.on_candles(broker.candles(720))
        if store.open_trade():
            return i
    raise AssertionError("aucun trade")


def test_risque_1pct_et_stop_pose():
    df = _random_ohlc(3000, 1)
    eng, broker, store, msgs = _engine(df)
    _run_until_trade(eng, broker, store, df)
    t = store.open_trade()
    assert t["qty"] * (t["entry_price"] - t["stop"]) <= 500 * 0.01 * 1.01
    assert broker.stop_status(t["stop_order_id"]).state == "open"
    assert any("ACHAT" in m for m in msgs)


def test_reconcile_repose_un_stop_disparu():
    df = _random_ohlc(3000, 1)
    eng, broker, store, msgs = _engine(df)
    _run_until_trade(eng, broker, store, df)
    t = store.open_trade()
    broker.cancel(t["stop_order_id"])
    broker.stops.pop(t["stop_order_id"])
    eng.reconcile()
    t2 = store.open_trade()
    assert t2["stop_order_id"] != t["stop_order_id"]
    assert broker.stop_status(t2["stop_order_id"]).state == "open"


def test_coupe_circuit_pause_sans_vendre():
    df = _random_ohlc(3000, 1)
    eng, broker, store, msgs = _engine(df, max_drawdown=0.25)
    i = _run_until_trade(eng, broker, store, df)
    store.insert_trade(symbol="X", entry_time="2020", entry_price=1, qty=0, initial_stop=0, stop=0,
                       exit_time="2020", exit_price=1, reason="test", fees=0, pnl=-200, r_multiple=0)
    broker.begin_bar(i + 1)
    eng.on_tick()
    assert eng.paused
    assert store.open_trade() is not None  # pas de vente forcée
    assert any("PAUSE" in m for m in msgs)


def test_dry_run_ne_passe_aucun_ordre():
    df = _random_ohlc(3000, 1)
    eng, broker, store, msgs = _engine(df, dry_run=True)
    for i in range(201, len(df)):
        broker.begin_bar(i)
        eng.on_candles(broker.candles(720))
    assert store.open_trade() is None and broker.quote == 500
    assert any("DRY RUN" in m for m in msgs)


def test_mode_live_exige_allow_live(monkeypatch):
    from crypto.bot import make_broker
    with pytest.raises(SystemExit, match="ALLOW_LIVE"):
        make_broker(BotConfig(allow_live=False), "live")


def test_boucle_principale_un_passage(tmp_path, monkeypatch):
    import crypto.bot as botmod
    df = _random_ohlc(800, 1)
    rb = ReplayBroker(df, "4h", 500, 0.0026, 0.0005)
    rb.begin_bar(len(df) - 1)
    monkeypatch.setattr(botmod, "make_broker", lambda cfg, mode: rb)
    monkeypatch.setenv("MODE", "testnet")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "bot.sqlite"))
    monkeypatch.setenv("TELEGRAM_TOKEN", "")
    monkeypatch.setattr("sys.argv", ["bot", "--once", "--env", ""])
    botmod.main()
    s = Store(str(tmp_path / "bot.sqlite"))
    assert s.get("last_candle_ms") == int(df.index[-1].value // 10**6)
    assert s.get("mode") == "testnet"
