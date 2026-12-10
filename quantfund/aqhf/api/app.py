"""API do backend (FastAPI).

Nesta etapa expõe: estado do Risk Engine, limites (somente leitura), circuit breakers,
kill switch e reset de breakers (ambos exigem token de operador), e registry de estratégias.
O loop de trading em tempo real e o stream WebSocket do dashboard são a Etapa 3/5.

Segurança: nenhuma credencial da Binance é exposta; não há endpoint que altere limites de risco.
"""
from __future__ import annotations

import hmac
import os

from fastapi import Depends, FastAPI, Header, HTTPException

from ..config import Settings
from ..risk.engine import Breaker, RiskEngine


def create_app(settings: Settings | None = None, risk: RiskEngine | None = None, registry=None) -> FastAPI:
    settings = settings or Settings.from_env()
    risk = risk or RiskEngine(settings.risk, settings.costs)
    app = FastAPI(title="AQHF", version="0.1.0")
    app.state.risk, app.state.settings, app.state.registry = risk, settings, registry

    def operator(x_operator_token: str = Header(default="")) -> None:
        expected = os.environ.get("AQHF_OPERATOR_TOKEN", "")
        if not expected or not hmac.compare_digest(expected, x_operator_token):
            raise HTTPException(status_code=403, detail="token de operador inválido")

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "mode": settings.mode.value}

    @app.get("/risk/limits")
    def limits() -> dict:
        return settings.risk.model_dump(mode="json")

    @app.get("/risk/status")
    def status() -> dict:
        return {
            "trading_allowed": risk.trading_allowed(),
            "breakers": {b.value: {"tripped": s.tripped, "since": s.since.isoformat() if s.since else None, "detail": s.detail}
                         for b, s in risk.breakers.items()},
            "peak_equity": risk.peak_equity, "day_start_equity": risk.day_start_equity,
            "consecutive_losses": risk.consecutive_losses, "events": risk.events[-100:],
        }

    @app.post("/risk/kill-switch", dependencies=[Depends(operator)])
    def kill() -> dict:
        policy = risk.kill_switch("botão de emergência (API)")
        return {"kill_switch": True, "policy": policy}

    @app.post("/risk/reset/{breaker}", dependencies=[Depends(operator)])
    def reset(breaker: str) -> dict:
        try:
            b = Breaker(breaker)
        except ValueError:
            raise HTTPException(404, "breaker desconhecido")
        return {"reset": risk.reset(b, operator=True), "breaker": b.value}

    @app.get("/strategies")
    def strategies(status: str | None = None) -> list[dict]:
        return registry.list(status) if registry else []

    return app
