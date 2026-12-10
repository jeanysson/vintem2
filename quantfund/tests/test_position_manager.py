from datetime import timedelta

import pytest

from aqhf.config import CostModel
from aqhf.core.types import Regime, Side
from aqhf.execution.position_manager import ManagedPosition
from helpers import T0, mk_signal

ZERO = CostModel(maker_fee=0, taker_fee=0, slippage_bps=0, slippage_atr_frac=0)


def pos(sig=None, fractions=(1.0,), costs=ZERO, fill=100.0):
    p = ManagedPosition(sig or mk_signal(), planned_qty=10, leverage=2, regime=Regime.STRONG_BULL, opened_at=T0,
                        entry_fractions=fractions)
    p.open(T0, fill, costs)
    return p


def bar(p, o, h, l, c, k=1, atr=1.0, costs=ZERO):
    p.simulate_bar(T0 + timedelta(minutes=15 * k), o, h, l, c, atr, costs)


def test_stop_checked_before_target_same_bar():
    p = pos()
    bar(p, 100, 107, 97, 101)
    assert p.closed and p.close_reason == "stop"
    assert p.net_pnl == pytest.approx(-20)
    assert p.r_multiple == pytest.approx(-1)


def test_gap_through_stop_fills_at_open():
    p = pos()
    bar(p, 96, 97, 95, 96.5)
    assert p.closed and p.fills[-1].price == 96


def test_partial_targets_and_breakeven():
    p = pos()
    bar(p, 100, 103.5, 99.5, 103)
    assert not p.closed and p.targets_hit == 1 and p.qty == pytest.approx(5)
    assert p.stop >= p.avg_entry                     # break-even
    bar(p, 103, 104, 99.0, 100, k=2)                 # volta e bate o BE
    assert p.closed and p.net_pnl == pytest.approx(15)  # 5 × 3 do alvo 1 + 0 no BE


def test_full_target_exit():
    p = pos()
    bar(p, 100, 106.5, 99.5, 106)
    assert p.closed and p.targets_hit == 2 and p.net_pnl == pytest.approx(5 * 3 + 5 * 6)


def test_trailing_moves_only_in_favor():
    p = pos(mk_signal(trailing_atr_mult=2.0, t2=120))
    bar(p, 100, 103.5, 99.5, 103)
    s1 = p.stop
    bar(p, 103, 108, 103, 108, k=2, atr=1.0)
    assert p.stop == pytest.approx(106) and p.stop > s1
    bar(p, 108, 108, 106.5, 107, k=3, atr=1.0)
    assert p.stop == pytest.approx(106)


def test_time_exit_executes_on_next_open():
    p = pos(mk_signal(max_bars=2))
    bar(p, 100, 101, 99.5, 100.5, k=1)
    bar(p, 100.5, 101, 99.5, 100.2, k=2)
    assert not p.closed and p.pending_exit == "tempo máximo"
    bar(p, 100.7, 101, 99.5, 100.2, k=3)
    assert p.closed and p.fills[-1].price == 100.7


def test_invalidation_exit():
    p = pos(mk_signal(meta={"invalidation": 99.0}))
    bar(p, 100, 100.2, 98.5, 98.8)
    assert p.pending_exit == "invalidação estrutural"


def test_short_side_accounting():
    sig = mk_signal(side=Side.SHORT, entry=100, stop=102, t1=97, t2=94)
    p = pos(sig)
    bar(p, 100, 100.5, 93.5, 94)
    assert p.closed and p.net_pnl == pytest.approx(5 * 3 + 5 * 6)


def test_scale_in_keeps_total_risk_within_plan():
    p = pos(fractions=(0.6, 0.4))
    assert p.qty == pytest.approx(6)
    bar(p, 100, 101.2, 99.8, 101.1)       # +0.55R → reforço agendado
    assert p.pending_add
    bar(p, 101.2, 101.4, 101.0, 101.3, k=2)
    assert p.qty == pytest.approx(10) and p.adds_done == 1
    assert p.current_risk() <= p.planned_risk + 1e-9


def test_scale_in_cancelled_if_no_longer_profitable():
    p = pos(fractions=(0.6, 0.4))
    bar(p, 100, 101.2, 99.8, 101.1)
    bar(p, 99.9, 100.2, 99.5, 100, k=2)
    assert p.qty == pytest.approx(6)


def test_fees_and_slippage_reduce_net():
    costs = CostModel(maker_fee=0.0002, taker_fee=0.0005, slippage_bps=2, slippage_atr_frac=0)
    p = pos(costs=costs)
    bar(p, 100, 106.5, 99.5, 106, costs=costs)
    assert p.net_pnl < p.realized_gross and p.fees > 0
