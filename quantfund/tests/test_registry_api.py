import pytest
from fastapi.testclient import TestClient

from aqhf.api.app import create_app
from aqhf.config import Settings
from aqhf.research.registry import StrategyRegistry, data_hash
from aqhf.storage.models import make_session_factory
from conftest import synthetic_ohlcv


@pytest.fixture
def reg():
    return StrategyRegistry(make_session_factory("sqlite://"))


def test_registry_lifecycle_enforced(reg):
    sid = reg.register("trend_momentum", "1", {"adx_min": 22})
    with pytest.raises(ValueError):
        reg.transition(sid, "CHAMPION", "pulando etapas")
    with pytest.raises(ValueError):
        reg.transition(sid, "CHALLENGER", "sem walk-forward")
    reg.add_evaluation(sid, "WALKFORWARD", {"approved": True, "pf": float("inf")}, "h", n_trials=9)
    reg.transition(sid, "CHALLENGER", "WF aprovado")
    with pytest.raises(ValueError):
        reg.transition(sid, "CHAMPION", "sem evidência")
    reg.transition(sid, "CHAMPION", "superior", {"superior": True, "dd_not_worse": True})
    sid2 = reg.register("trend_momentum", "2", {"adx_min": 25})
    reg.add_evaluation(sid2, "WALKFORWARD", {"approved": True}, "h", n_trials=9)
    reg.transition(sid2, "CHALLENGER", "ok")
    reg.transition(sid2, "CHAMPION", "superior", {"superior": True, "dd_not_worse": True})
    assert [s["id"] for s in reg.list("CHAMPION")] == [sid2]
    assert [s["id"] for s in reg.list("RETIRED")] == [sid]
    assert reg.total_trials("trend_momentum") == 18


def test_data_hash_changes_with_data():
    a = synthetic_ohlcv(100)
    b = a.copy(); b.iloc[50, 3] += 1
    assert data_hash({"X": a}) != data_hash({"X": b})


def test_api_kill_switch_requires_operator(monkeypatch, reg):
    monkeypatch.setenv("AQHF_OPERATOR_TOKEN", "secret-token")
    app = create_app(Settings(), registry=reg)
    c = TestClient(app)
    assert c.get("/health").json()["mode"] == "paper"
    assert c.post("/risk/kill-switch").status_code == 403
    assert c.post("/risk/kill-switch", headers={"X-Operator-Token": "secret-token"}).json()["kill_switch"]
    assert c.get("/risk/status").json()["trading_allowed"] is False
    assert c.post("/risk/reset/kill_switch", headers={"X-Operator-Token": "secret-token"}).json()["reset"]
    assert c.get("/risk/status").json()["trading_allowed"] is True


def test_api_has_no_endpoint_to_change_limits(reg):
    app = create_app(Settings(), registry=reg)
    methods = {(r.path, m) for r in app.routes for m in getattr(r, "methods", set())}
    assert not any(p.startswith("/risk/limits") and m in {"POST", "PUT", "PATCH", "DELETE"} for p, m in methods)
