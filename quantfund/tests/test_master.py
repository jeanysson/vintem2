from aqhf.core.types import Regime, Side
from aqhf.master import AIMaster
from helpers import mk_signal


def test_skip_abnormal_and_unknown():
    m = AIMaster()
    for r in (Regime.ABNORMAL, Regime.UNKNOWN):
        assert m.decide("X", [mk_signal()], r).action == "SKIP"


def test_open_good_trend_signal_in_strong_trend():
    d = AIMaster().decide("X", [mk_signal()], Regime.STRONG_BULL, mtf_score=0.8)
    assert d.action == "OPEN" and d.signal is not None and "trend_momentum" in d.reason


def test_rejects_low_reward_risk_after_costs():
    d = AIMaster().decide("X", [mk_signal(t1=100.5, t2=101.0)], Regime.STRONG_BULL, mtf_score=1)
    assert d.action == "SKIP" and "R:R" in d.reason


def test_conflict_between_strategies_skips():
    long_ = mk_signal(strategy="vol_breakout@15m")
    short = mk_signal(side=Side.SHORT, entry=100, stop=102, t1=97, t2=94, strategy="vol_breakout@15m")
    d = AIMaster().decide("X", [long_, short], Regime.HIGH_VOL, mtf_score=0.0)
    assert d.action == "SKIP" and "conflito" in d.reason


def test_mean_reversion_penalized_in_strong_trend():
    m = AIMaster()
    mr = mk_signal(strategy="mean_reversion@15m", strength=0.8)
    assert m.decide("X", [mr], Regime.RANGE).score > m.decide("X", [mr], Regime.STRONG_BULL).score


def test_learning_reduces_weight_of_losing_strategy():
    m = AIMaster()
    before = m.decide("X", [mk_signal()], Regime.STRONG_BULL, 0.8).score
    for _ in range(40):
        m.learn("trend_momentum@15m", Regime.STRONG_BULL, -1.0)
    after = m.decide("X", [mk_signal()], Regime.STRONG_BULL, 0.8).score
    assert after < before
    assert m.tracker.win_prob("A", Regime.STRONG_BULL) < 0.1


def test_size_factor_never_above_one():
    assert AIMaster().size_factor(5.0) == 1.0
