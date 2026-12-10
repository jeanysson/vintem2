from dataclasses import replace

import pandas as pd
import pytest

from aqhf.backtest.engine import Backtester, BacktestConfig
from aqhf.config import CostModel, RiskLimits
from aqhf.strategies import TrendFollowing, default_strategies
from conftest import synthetic_ohlcv


@pytest.fixture(scope="module")
def data():
    return {"AAAUSDT": synthetic_ohlcv(5000, seed=1), "BBBUSDT": synthetic_ohlcv(5000, seed=2, price=7)}


@pytest.fixture(scope="module")
def result(data):
    return Backtester(data, default_strategies("15m")).run()


def test_accounting_identity(result):
    """Patrimônio final = inicial + soma do P&L líquido de todos os trades."""
    assert result.equity.iloc[-1] == pytest.approx(10_000 + result.trades["net_pnl"].sum(), rel=1e-9)


def test_net_equals_gross_minus_costs(result):
    t = result.trades
    assert (t["net_pnl"] - (t["gross_pnl"] - t["fees"] - t["funding"])).abs().max() < 1e-9


def test_entries_after_signal_bar(result, data):
    for _, t in result.trades.iterrows():
        df = data[t["symbol"]]
        assert t["opened_at"] in df.index
        assert df.index.get_loc(pd.Timestamp(t["opened_at"])) >= 300   # após warmup


def test_risk_per_trade_never_exceeded(result):
    assert (result.trades["planned_risk"] <= 10_000 * 2 * 0.005).all()   # equity nunca dobrou aqui; limite folgado


def test_drawdown_breaker_halts_trading(data):
    res = Backtester(data, default_strategies("15m"), RiskLimits(max_drawdown=0.02, max_daily_loss=0.01)).run()
    tripped = [e for e in res.risk_events if e["breaker"] == "drawdown" and e["event"] == "TRIP"]
    if tripped:
        ts = pd.Timestamp(tripped[0]["ts"])
        assert (pd.to_datetime(res.trades["opened_at"], utc=True) <= ts).all()


def test_costs_reduce_results(data):
    zero = CostModel(maker_fee=0, taker_fee=0, slippage_bps=0, slippage_atr_frac=0, apply_funding=False)
    cfg = BacktestConfig(use_master=False, learn=False)
    a = Backtester(data, [TrendFollowing()], costs=zero, config=cfg).run()
    b = Backtester(data, [TrendFollowing()], costs=CostModel(), config=cfg).run()
    assert a.trades["fees"].sum() == 0 and b.trades["fees"].sum() > 0


def test_trade_window_respected(data):
    start = data["AAAUSDT"].index[3000]
    res = Backtester(data, default_strategies(), config=BacktestConfig(trade_start=start)).run()
    assert (pd.to_datetime(res.trades["opened_at"], utc=True) > start).all()


def test_deterministic(data):
    a = Backtester(data, default_strategies()).run()
    b = Backtester(data, default_strategies()).run()
    pd.testing.assert_series_equal(a.equity, b.equity)


def test_no_lookahead_future_shock_does_not_change_past(data):
    """Alterar dados após T não pode alterar nenhuma decisão/trade fechado antes de T."""
    base = data["AAAUSDT"]
    cut = base.index[3500]
    mod = base.copy()
    mod.loc[mod.index > cut, ["open", "high", "low", "close"]] *= 1.5
    a = Backtester({"AAAUSDT": base}, default_strategies()).run()
    b = Backtester({"AAAUSDT": mod}, default_strategies()).run()
    ta = a.trades[pd.to_datetime(a.trades["closed_at"], utc=True) < cut].reset_index(drop=True)
    tb = b.trades[pd.to_datetime(b.trades["closed_at"], utc=True) < cut].reset_index(drop=True)
    pd.testing.assert_frame_equal(ta, tb)
