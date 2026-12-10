from datetime import timedelta
from decimal import Decimal

import pytest

from aqhf.config import RiskLimits
from aqhf.core.types import Side
from aqhf.exchange.filters import SymbolFilters
from aqhf.risk.engine import AccountState, Breaker, OpenRisk, RiskEngine
from helpers import T0, mk_signal

F = SymbolFilters("BTCUSDT", Decimal("0.1"), Decimal("0.001"), Decimal("0.001"), Decimal("1000"),
                  Decimal("0.001"), Decimal("1000"), Decimal("5"))


def acct(eq=10_000.0, positions=()):
    return AccountState(eq, eq, list(positions))


def test_position_size_respects_risk_per_trade():
    r = RiskEngine(RiskLimits())
    r.update_equity(10_000, T0)
    v = r.evaluate(mk_signal(), acct(), F)
    assert v.approved
    assert v.order.risk_amount <= 10_000 * 0.005 + 1e-9
    assert v.order.risk_amount > 10_000 * 0.005 * 0.95


def test_leverage_dynamic_and_liquidation_beyond_stop():
    r = RiskEngine(RiskLimits(max_leverage=10))
    r.update_equity(10_000, T0)
    v = r.evaluate(mk_signal(), acct(eq=10_000), F)
    o = v.order
    assert 1 <= o.leverage <= 10
    assert o.est_liquidation_price < o.signal.stop  # long: liquidação abaixo do stop
    dist_liq, dist_stop = o.signal.entry - o.est_liquidation_price, o.signal.entry - o.signal.stop
    assert dist_liq >= 3 * dist_stop * 0.99


def test_rejects_when_breaker_tripped():
    r = RiskEngine(RiskLimits())
    r.update_equity(10_000, T0)
    r.trip(Breaker.SPREAD, "teste", T0)
    assert not r.evaluate(mk_signal(), acct(), F).approved


def test_max_positions_and_opposite_side():
    r = RiskEngine(RiskLimits(max_positions=1))
    r.update_equity(10_000, T0)
    pos = [OpenRisk("ETHUSDT", Side.LONG, 1000, 10)]
    assert "máximo" in r.evaluate(mk_signal(), acct(positions=pos), F).reason
    r2 = RiskEngine(RiskLimits())
    r2.update_equity(10_000, T0)
    pos = [OpenRisk("BTCUSDT", Side.SHORT, 1000, 10)]
    assert "oposta" in r2.evaluate(mk_signal(), acct(positions=pos), F).reason


def test_correlated_cluster_limits_risk():
    L = RiskLimits(max_cluster_risk=0.01, max_risk_per_symbol=0.01)
    r = RiskEngine(L)
    r.update_equity(10_000, T0)
    pos = [OpenRisk("ETHUSDT", Side.LONG, 5000, 80)]
    v = r.evaluate(mk_signal(), acct(positions=pos), F, correlations={"ETHUSDT": 0.95})
    assert not v.approved and "cluster" in v.reason
    v2 = r.evaluate(mk_signal(), acct(positions=pos), F, correlations={"ETHUSDT": 0.2})
    assert v2.approved


def test_daily_loss_breaker_and_auto_reset_next_day():
    r = RiskEngine(RiskLimits())
    r.update_equity(10_000, T0)
    r.update_equity(9_790, T0 + timedelta(hours=5))
    assert r.breakers[Breaker.DAILY_LOSS].tripped
    r.update_equity(9_790, T0 + timedelta(days=1, minutes=1))
    assert not r.breakers[Breaker.DAILY_LOSS].tripped


def test_drawdown_is_critical_requires_operator():
    r = RiskEngine(RiskLimits())
    r.update_equity(10_000, T0)
    for d in range(1, 6):
        r.update_equity(10_000 * (1 - 0.017 * d), T0 + timedelta(days=d))
    assert r.breakers[Breaker.DRAWDOWN].tripped
    assert r.reset(Breaker.DRAWDOWN, operator=False) is False
    r.auto_recover(T0 + timedelta(days=30))
    assert r.breakers[Breaker.DRAWDOWN].tripped
    assert r.reset(Breaker.DRAWDOWN, operator=True) is True


def test_consecutive_losses_pause_and_cooldown():
    r = RiskEngine(RiskLimits(max_consecutive_losses=3))
    for _ in range(3):
        r.on_trade_closed(-10, T0)
    assert r.breakers[Breaker.CONSECUTIVE_LOSSES].tripped
    r.auto_recover(T0 + timedelta(hours=1))
    assert r.breakers[Breaker.CONSECUTIVE_LOSSES].tripped
    r.auto_recover(T0 + timedelta(hours=13))
    assert not r.breakers[Breaker.CONSECUTIVE_LOSSES].tripped


def test_kill_switch_blocks_and_returns_policy():
    r = RiskEngine(RiskLimits())
    r.update_equity(10_000, T0)
    assert r.kill_switch() == "hold"
    assert not r.evaluate(mk_signal(), acct(), F).approved
    assert r.reset(Breaker.KILL_SWITCH) is False


def test_scale_in_only_when_in_profit():
    r = RiskEngine(RiskLimits())
    cur = OpenRisk("BTCUSDT", Side.LONG, 1000, 20)
    assert not r.approve_scale_in(cur, 10, acct(), in_profit=False).approved
    assert r.approve_scale_in(cur, 10, acct(), in_profit=True).approved
    assert not r.approve_scale_in(cur, 500, acct(), in_profit=True).approved


def test_min_notional_rejection():
    r = RiskEngine(RiskLimits())
    r.update_equity(20, T0)
    v = r.evaluate(mk_signal(entry=60000, stop=59000, t1=62000, t2=64000, atr=300), acct(eq=20), F)
    assert not v.approved and ("minQty" in v.reason or "minNotional" in v.reason)


def test_slippage_and_spread_breakers():
    r = RiskEngine(RiskLimits(max_slippage_bps=10))
    r.on_execution(100.0, 100.5, Side.LONG)
    assert r.breakers[Breaker.SLIPPAGE].tripped
    assert not r.check_spread(50)


def test_engine_keeps_own_limits_copy():
    L = RiskLimits()
    r = RiskEngine(L)
    assert r.limits == L and r.limits is not L
    with pytest.raises(Exception):
        r.limits.risk_per_trade = 0.01


def test_stress_estimate():
    r = RiskEngine(RiskLimits())
    a = acct(positions=[OpenRisk("ETHUSDT", Side.LONG, 10_000, 50)])
    assert r.stress(a, {"ETHUSDT": 1.2}, -0.10) == pytest.approx(0.12)
