import pytest
from pydantic import ValidationError

from aqhf.config import REAL_CONFIRM_PHRASE, Mode, RiskLimits, Settings


def test_defaults_match_spec():
    L = RiskLimits()
    assert L.risk_per_trade == 0.005 and L.max_daily_loss == 0.02 and L.max_drawdown == 0.08


@pytest.mark.parametrize("kw", [{"risk_per_trade": 0.02}, {"risk_per_trade": 0.001}, {"max_leverage": 50},
                                {"max_daily_loss": 0.09, "max_drawdown": 0.08}])
def test_limits_out_of_range_rejected(kw):
    with pytest.raises(ValidationError):
        RiskLimits(**kw)


def test_limits_are_immutable():
    L = RiskLimits()
    with pytest.raises(ValidationError):
        L.risk_per_trade = 0.01


def test_real_mode_requires_explicit_confirmation(monkeypatch):
    monkeypatch.delenv("AQHF_REAL_CONFIRM", raising=False)
    with pytest.raises(ValidationError):
        Settings(mode=Mode.REAL, api_key="k", api_secret="s")
    monkeypatch.setenv("AQHF_REAL_CONFIRM", REAL_CONFIRM_PHRASE)
    assert Settings(mode=Mode.REAL, api_key="k", api_secret="s").mode is Mode.REAL


def test_testnet_requires_keys():
    with pytest.raises(ValidationError):
        Settings(mode=Mode.TESTNET)


def test_default_mode_is_paper(monkeypatch):
    monkeypatch.delenv("AQHF_MODE", raising=False)
    assert Settings.from_env().mode is Mode.PAPER


def test_secret_not_in_repr():
    s = Settings(api_key="KEY123", api_secret="SECRET456")
    assert "SECRET456" not in repr(s) and "KEY123" not in repr(s)
