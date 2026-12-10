import numpy as np
import pandas as pd

from aqhf import mtf
from aqhf.core.types import Regime
from aqhf.regime import classify
from conftest import synthetic_ohlcv


def test_resample_drops_incomplete():
    df = synthetic_ohlcv(10, freq="15min")       # 2.5 horas
    h = mtf.resample(df, "1h", "15m")
    assert len(h) == 2


def test_align_has_no_lookahead():
    base = synthetic_ohlcv(2000)
    h = mtf.resample(base, "1h", "15m")
    al = mtf.align(base, h[["close"]], "1h", "15m")["1h_close"]
    for t in base.index[500:520]:
        trunc = base[base.index <= t]
        hv = mtf.resample(trunc, "1h", "15m")
        expected = hv["close"].iloc[-1]
        assert al.loc[t] == expected


def test_htf_bar_available_at_last_component():
    base = synthetic_ohlcv(100)
    h = mtf.resample(base, "1h", "15m")
    al = mtf.align(base, h[["close"]], "1h", "15m")["1h_close"]
    t0 = h.index[1]
    assert al.loc[t0 + pd.Timedelta("30min")] == h["close"].iloc[0]       # barra 1h atual ainda aberta
    assert al.loc[t0 + pd.Timedelta("45min")] == h["close"].iloc[1]       # última barra componente: fechou


def _trend(n, drift, vol=0.003, seed=0):
    return synthetic_ohlcv(n, seed=seed, regimes=False, freq="1h") if drift == 0 else _drifted(n, drift, vol, seed)


def _drifted(n, drift, vol, seed):
    rng = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(drift + vol * rng.standard_normal(n)))
    o = np.concatenate([[100], c[:-1]])
    return pd.DataFrame({"open": o, "high": np.maximum(o, c) * 1.001, "low": np.minimum(o, c) * 0.999, "close": c,
                         "volume": 1.0}, index=pd.date_range("2024", periods=n, freq="1h", tz="UTC"))


def test_regime_strong_bull_and_bear():
    up = classify(_drifted(1500, 0.004, 0.002, 1))["regime"].iloc[-300:]
    dn = classify(_drifted(1500, -0.004, 0.002, 2))["regime"].iloc[-300:]
    assert (up == Regime.STRONG_BULL.value).mean() > 0.6
    assert (dn == Regime.STRONG_BEAR.value).mean() > 0.6


def test_regime_range_on_noise():
    r = classify(_drifted(1500, 0.0, 0.003, 3))["regime"].iloc[-500:]
    assert (r == Regime.RANGE.value).mean() > 0.3
    assert (r == Regime.STRONG_BULL.value).mean() < 0.2


def test_regime_abnormal_on_shock():
    df = _drifted(1500, 0.0, 0.003, 4)
    df.iloc[-2, df.columns.get_loc("close")] *= 1.15
    df.iloc[-2, df.columns.get_loc("high")] = df["close"].iloc[-2] * 1.01
    assert classify(df)["regime"].iloc[-1] == Regime.ABNORMAL.value


def test_regime_unknown_during_warmup():
    assert classify(_drifted(1500, 0.001, 0.003, 5))["regime"].iloc[10] == Regime.UNKNOWN.value


def test_regime_is_causal():
    df = _drifted(1500, 0.001, 0.004, 9)
    full = classify(df)
    part = classify(df.iloc[:900])
    pd.testing.assert_frame_equal(full.iloc[:900], part)
