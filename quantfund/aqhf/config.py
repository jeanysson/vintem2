"""Configuração do sistema.

`RiskLimits` é imutável (frozen) e validado contra faixas rígidas. Nenhum componente de IA
recebe uma forma de alterá-lo: o Risk Engine guarda sua própria cópia, e o único caminho para
mudar limites é reiniciar o processo com uma nova configuração assinada pelo operador.
"""
from __future__ import annotations

import os
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Mode(str, Enum):
    BACKTEST = "backtest"
    PAPER = "paper"
    TESTNET = "testnet"
    REAL = "real"


REAL_CONFIRM_PHRASE = "I_ACCEPT_REAL_TRADING_RISK"


class CloseOnKillPolicy(str, Enum):
    FLATTEN = "flatten"            # encerra todas as posições a mercado
    HOLD_WITH_STOPS = "hold"       # bloqueia entradas, mantém posições protegidas por stop


class RiskLimits(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    risk_per_trade: float = Field(0.005, ge=0.0025, le=0.01)
    max_daily_loss: float = Field(0.02, ge=0.005, le=0.05)
    max_drawdown: float = Field(0.08, ge=0.02, le=0.20)
    max_gross_exposure: float = Field(3.0, ge=0.5, le=5.0)     # notional / equity
    max_positions: int = Field(5, ge=1, le=20)
    max_risk_per_symbol: float = Field(0.01, ge=0.0025, le=0.02)
    max_cluster_risk: float = Field(0.015, ge=0.0025, le=0.03)  # risco somado de posições correlacionadas
    max_leverage: int = Field(5, ge=1, le=10)
    max_correlation: float = Field(0.8, ge=0.3, le=0.99)
    max_consecutive_losses: int = Field(4, ge=2, le=20)
    max_spread_bps: float = Field(8.0, gt=0, le=50)
    max_slippage_bps: float = Field(25.0, gt=0, le=200)
    max_execution_errors: int = Field(5, ge=1, le=50)
    min_reward_risk: float = Field(1.0, ge=1.0, le=5.0)   # piso absoluto (líquido de custos)
    liquidation_buffer: float = Field(3.0, ge=1.5, le=10.0)    # dist. liquidação >= k × dist. stop
    kill_policy: CloseOnKillPolicy = CloseOnKillPolicy.HOLD_WITH_STOPS

    @model_validator(mode="after")
    def _consistency(self) -> "RiskLimits":
        if self.max_daily_loss > self.max_drawdown:
            raise ValueError("max_daily_loss não pode exceder max_drawdown")
        if self.risk_per_trade > self.max_risk_per_symbol:
            raise ValueError("risk_per_trade não pode exceder max_risk_per_symbol")
        if self.max_risk_per_symbol > self.max_cluster_risk:
            raise ValueError("max_risk_per_symbol não pode exceder max_cluster_risk")
        return self


class CostModel(BaseModel):
    model_config = ConfigDict(frozen=True)

    maker_fee: float = 0.0002
    taker_fee: float = 0.0005
    slippage_bps: float = 2.0          # slippage fixo em bps sobre ordens a mercado/stop
    slippage_atr_frac: float = 0.02    # slippage adicional como fração do ATR
    apply_funding: bool = True


class Settings(BaseModel):
    mode: Mode = Mode.PAPER
    risk: RiskLimits = RiskLimits()
    costs: CostModel = CostModel()
    database_url: str = "sqlite:///aqhf.db"
    api_key: str | None = Field(default=None, repr=False)
    api_secret: str | None = Field(default=None, repr=False)

    @model_validator(mode="after")
    def _guard_real(self) -> "Settings":
        if self.mode == Mode.REAL and os.environ.get("AQHF_REAL_CONFIRM") != REAL_CONFIRM_PHRASE:
            raise ValueError(
                "Modo REAL exige autorização expressa: defina "
                f"AQHF_REAL_CONFIRM={REAL_CONFIRM_PHRASE}"
            )
        if self.mode in (Mode.TESTNET, Mode.REAL) and not (self.api_key and self.api_secret):
            raise ValueError("Modos TESTNET/REAL exigem BINANCE_API_KEY e BINANCE_API_SECRET no ambiente")
        return self

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            mode=Mode(os.environ.get("AQHF_MODE", "paper").lower()),
            database_url=os.environ.get("AQHF_DATABASE_URL", "sqlite:///aqhf.db"),
            api_key=os.environ.get("BINANCE_API_KEY") or None,
            api_secret=os.environ.get("BINANCE_API_SECRET") or None,
        )
