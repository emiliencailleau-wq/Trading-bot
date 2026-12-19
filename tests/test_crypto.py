import numpy as np
import pandas as pd

from crypto.backtest import RiskConfig, run
from crypto.data import load_csv, resample
from crypto.strategy import StrategyConfig, indicators


def _random_ohlc(n=1500, seed=0):
    rng = np.random.default_rng(seed)
    close = 30000 * np.exp(np.cumsum(rng.normal(0.0003, 0.01, n)))
    open_ = np.r_[close[0], close[:-1]]
    high = np.maximum(open_, close) * (1 + rng.uniform(0, 0.005, n))
    low = np.minimum(open_, close) * (1 - rng.uniform(0, 0.005, n))
    idx = pd.date_range("2023-01-01", periods=n, freq="4h", tz="UTC")
    return pd.DataFrame({"open": open_, "high": high, "low": low, "close": close, "volume": 1.0}, index=idx)


def test_no_lookahead():
    df = _random_ohlc()
    full = indicators(df, StrategyConfig())
    cut = indicators(df.iloc[:900], StrategyConfig())
    cols = ["ema_fast", "ema_slow", "ema_trend", "rsi", "adx", "atr", "entry_signal"]
    pd.testing.assert_frame_equal(full[cols].iloc[:900], cut[cols])


def test_risk_per_trade_and_cap():
    df = _random_ohlc(seed=3)
    res = run(df, StrategyConfig(), RiskConfig(maker_fee=0, taker_fee=0, slippage=0))
    assert res.trades
    eq = res.equity
    for t in res.trades:
        capital = eq[eq.index < t.entry_time].iloc[-1]
        risk = t.qty * (t.entry_price - t.stop)
        assert risk <= capital * 0.01 + 1e-6
        assert t.qty * t.entry_price <= capital * 0.95 + 1e-6


def test_stop_loss_cost_about_1R_and_cooldown():
    df = _random_ohlc(seed=5)
    strat = StrategyConfig()
    res = run(df, strat, RiskConfig(maker_fee=0, taker_fee=0, slippage=0))
    stops = [t for t in res.trades if t.reason == "stop"]
    assert stops
    for t in stops:
        assert t.r_multiple <= -0.99  # au moins -1R (plus si gap à l'ouverture)
    idx = df.index
    for prev, nxt in zip(res.trades, res.trades[1:]):
        if prev.reason == "stop":
            # signal au plus tôt 2 bougies après le stop, exécuté à la bougie suivante
            assert idx.get_loc(nxt.entry_time) - idx.get_loc(prev.exit_time) >= strat.cooldown_bars + 1


def test_resample_and_csv(tmp_path):
    idx = pd.date_range("2024-01-01", periods=10, freq="1h", tz="UTC")
    df = pd.DataFrame({"open": range(10), "high": range(1, 11), "low": range(10), "close": range(10), "volume": 1.0}, index=idx, dtype=float)
    r = resample(df, "4h")
    assert len(r) == 2  # la 3e bougie 4h (2 h seulement) est écartée
    assert r.iloc[0].tolist() == [0, 4, 0, 3, 4]
    p = tmp_path / "x.csv"
    out = df.copy()
    out.insert(0, "timestamp", idx.as_unit("ms").asi8)
    out.to_csv(p, index=False)
    pd.testing.assert_frame_equal(load_csv(p), df, check_names=False, check_freq=False, check_index_type=False)
