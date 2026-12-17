import pandas as pd
import pytest

from bot import live, signal as sig


def prices(iwda, gold, cash):
    idx = pd.bdate_range("2020-01-01", periods=300)
    df = pd.DataFrame({"IWDA.AS": 100.0, "4GLD.DE": 100.0, "XEON.DE": 100.0}, index=idx)
    df.iloc[-1] = [100 * (1 + iwda), 100 * (1 + gold), 100 * (1 + cash)]
    return df


def test_signal_best_risky():
    assert sig.compute(prices(0.10, 0.05, 0.03)).target == "IWDA.AS"
    assert sig.compute(prices(0.02, 0.08, 0.03)).target == "4GLD.DE"


def test_signal_cash_when_risky_below_cash():
    assert sig.compute(prices(-0.05, 0.01, 0.03)).target == "XEON.DE"


def test_plan_no_trade_when_already_held():
    assert live.plan_orders("IWDA.AS", {"IWDA.AS": 1}, 200, 70, {"IWDA.AS": 125}) == []


def test_plan_switch_whole_shares():
    px = {"IWDA.AS": 125.0, "4GLD.DE": 110.0}
    orders = live.plan_orders("4GLD.DE", {"IWDA.AS": 1}, 200, 75, px)
    assert orders == [("SELL", "IWDA.AS", 1), ("BUY", "4GLD.DE", 1)]


def test_kill_switch_pauses_without_selling(tmp_path, monkeypatch):
    monkeypatch.setattr(live, "PAUSE", tmp_path / "PAUSE")
    monkeypatch.setattr(live, "ROOT", tmp_path)
    state = {"capital_depart": 200}
    assert live.check_kill_switch(160, state) is False
    assert live.check_kill_switch(150, state) is True
    assert (tmp_path / "PAUSE").exists() and (tmp_path / "ALERTE.txt").exists()
    assert live.check_kill_switch(300, state) is True  # reste en pause tant que PAUSE existe
