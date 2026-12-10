import numpy as np
import pandas as pd
import pytest

from aqhf.backtest.engine import BacktestConfig
from aqhf.research import metrics, validation
from aqhf.strategies import TrendFollowing
from conftest import synthetic_ohlcv


def test_purged_kfold_no_overlap_and_embargo():
    n = 1000
    for train, test in validation.purged_kfold(n, 5, embargo=0.02, label_horizon=10):
        assert len(set(train) & set(test)) == 0
        hi = test.max()
        assert not any((train > hi) & (train <= hi + 20))
        lo = test.min()
        assert not any((train >= lo - 10) & (train < lo))


def test_deflated_sharpe_penalizes_trials():
    rng = np.random.default_rng(0)
    r = pd.Series(rng.normal(0.001, 0.01, 500))
    assert validation.deflated_sharpe(r, 1) > validation.deflated_sharpe(r, 1000)


def test_deflated_sharpe_noise_is_low():
    rng = np.random.default_rng(1)
    r = pd.Series(rng.normal(0.0, 0.01, 500))
    assert validation.deflated_sharpe(r, 100) < 0.5


def test_monte_carlo_drawdown_monotone():
    mc = validation.monte_carlo_drawdown(np.array([10, -5, 8, -12, 3, 7, -4] * 20), 1000, 500)
    assert 0 <= mc["dd_p50"] <= mc["dd_p95"] <= 1


def test_bootstrap_superiority_detects_clear_edge():
    idx = pd.date_range("2024", periods=300, freq="D")
    rng = np.random.default_rng(2)
    champ = pd.Series(rng.normal(0, 0.01, 300), index=idx)
    chall = champ + 0.004
    assert validation.bootstrap_superiority(chall, champ)["superior"]
    assert not validation.bootstrap_superiority(champ, champ + 0.0)["superior"]


def test_approval_gate_lists_failures():
    oos = {"trades": 20, "profit_factor": 1.0, "max_drawdown": 0.3, "monthly_positive_ratio": 0.3, "by_regime": {}}
    ok, fails = validation.approve(oos, dsr=0.2, plateau=0.2, mc={"dd_p95": 0.5}, stressed_pf=0.8)
    assert not ok and len(fails) >= 8


def test_metrics_basic():
    idx = pd.date_range("2024", periods=5, freq="D", tz="UTC")
    eq = pd.Series([100, 110, 99, 120, 108], index=idx, dtype=float)
    assert metrics.max_drawdown(eq) == pytest.approx(0.1)
    assert metrics.profit_factor(pd.Series([10.0, -5.0, 5.0])) == pytest.approx(3.0)


def test_walk_forward_oos_after_train():
    data = {"AAAUSDT": synthetic_ohlcv(8000, seed=5)}   # ~83 dias de 15m
    wf = validation.walk_forward(data, TrendFollowing(), {"adx_min": [18.0, 25.0]}, train_days=30, test_days=10,
                                 warmup_days=7, base_cfg=BacktestConfig(use_master=False, learn=False))
    assert len(wf.folds) >= 3
    for f in wf.folds:
        assert f.train[1] <= f.test[0]
    for a, b in zip(wf.folds, wf.folds[1:]):
        assert a.test[1] <= b.test[0]
    if len(wf.oos_trades):
        opened = pd.to_datetime(wf.oos_trades["opened_at"], utc=True)
        assert (opened >= wf.folds[0].test[0]).all()
    assert wf.total_trials == 2 * len(wf.folds)
