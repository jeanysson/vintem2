import pytest

from aqhf.strategies import default_strategies
from conftest import synthetic_ohlcv


@pytest.mark.parametrize("st", default_strategies("15m"), ids=lambda s: s.name)
def test_signals_are_valid_and_causal(st):
    df = synthetic_ohlcv(5000, seed=11)
    feat = st.prepare(df)
    found = 0
    for i in range(400, len(feat)):
        s = st.signal_at(feat, i, "X")
        if s is None:
            continue
        s.validate()
        assert 0 <= s.strength <= 1 and s.risk_per_unit > 0
        # mesmo sinal com dados truncados em i (nenhum dado futuro)
        trunc = st.prepare(df.iloc[: i + 1])
        s2 = st.signal_at(trunc, i, "X")
        assert s2 is not None and s2.side == s.side and s2.entry == pytest.approx(s.entry) and s2.stop == pytest.approx(s.stop)
        found += 1
        if found >= 3:
            break
    assert found > 0, "nenhum sinal gerado no dado sintético"


def test_describe_and_with_params():
    st = default_strategies()[0]
    st2 = st.with_params(adx_min=30.0)
    assert st2.params.adx_min == 30.0 and st.params.adx_min != 30.0
    assert st.describe()["family"] == "A"


@pytest.mark.parametrize("st", default_strategies("1h"), ids=lambda s: s.name)
def test_base_timeframe_that_is_also_context(st):
    from aqhf import mtf
    df = mtf.resample(synthetic_ohlcv(12000, seed=3), "1h", "15m")
    feat = st.prepare(df)
    assert "mtf_score" in feat and feat["mtf_score"].notna().all()
    for i in range(200, len(feat)):
        s = st.signal_at(feat, i, "X")
        if s is not None:
            s.validate()
