import numpy as np
import pandas as pd
import pytest

from aqhf import indicators as ind
from conftest import synthetic_ohlcv


def _causal(fn, df, cut=3000):
    full = fn(df)
    part = fn(df.iloc[:cut])
    pd.testing.assert_frame_equal(full.iloc[:cut].to_frame() if isinstance(full, pd.Series) else full.iloc[:cut],
                                  part.to_frame() if isinstance(part, pd.Series) else part, check_exact=False, rtol=1e-9)


@pytest.mark.parametrize("fn", [
    lambda d: ind.rsi(d["close"]), lambda d: ind.macd(d["close"]), lambda d: ind.bollinger(d["close"]),
    lambda d: ind.atr(d), lambda d: ind.adx(d), lambda d: ind.vwap(d), lambda d: ind.donchian(d),
    lambda d: ind.zscore(d["close"]), lambda d: ind.relative_volume(d["volume"]), lambda d: ind.efficiency_ratio(d["close"]),
    lambda d: ind.pivots(d), lambda d: ind.divergence(d["close"], ind.rsi(d["close"]), d),
    lambda d: ind.percentile_rank(ind.bollinger(d["close"])["width"], 100), lambda d: ind.add_standard(d),
])
def test_indicators_are_causal(fn):
    """Truncar o futuro não pode alterar nenhum valor passado (anti look-ahead)."""
    _causal(fn, synthetic_ohlcv(4000))


def test_rsi_bounds(ohlcv):
    r = ind.rsi(ohlcv["close"]).dropna()
    assert r.between(0, 100).all()


def test_rsi_monotonic_up_is_100():
    s = pd.Series(np.arange(1, 50, dtype=float))
    assert ind.rsi(s).iloc[-1] == 100.0


def test_atr_positive(ohlcv):
    assert (ind.atr(ohlcv).dropna() > 0).all()


def test_donchian_excludes_current_bar(ohlcv):
    dc = ind.donchian(ohlcv, 20)
    i = 100
    assert dc["upper"].iloc[i] == ohlcv["high"].iloc[i - 20:i].max()


def test_vwap_resets_daily(ohlcv):
    v = ind.vwap(ohlcv)
    first_of_day = ohlcv.index[ohlcv.index.normalize() == ohlcv.index][1]
    row = ohlcv.loc[first_of_day]
    assert v.loc[first_of_day] == pytest.approx((row.high + row.low + row.close) / 3)


def test_pivot_published_only_after_confirmation():
    df = synthetic_ohlcv(500)
    pv = ind.pivots(df, 3, 3)
    t = pv["pivot_high"].dropna().index[0]
    i = df.index.get_loc(t)
    assert pv["pivot_high"].iloc[i] == df["high"].iloc[i - 3]


def test_bollinger_contains_mid(ohlcv):
    bb = ind.bollinger(ohlcv["close"]).dropna()
    assert (bb["lower"] <= bb["mid"]).all() and (bb["mid"] <= bb["upper"]).all()
