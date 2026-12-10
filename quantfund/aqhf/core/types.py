"""Tipos de domínio compartilhados por todos os modos (backtest/paper/testnet/real)."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Side(int, Enum):
    LONG = 1
    SHORT = -1

    @property
    def order_side(self) -> str:
        return "BUY" if self is Side.LONG else "SELL"

    @property
    def opposite(self) -> "Side":
        return Side.SHORT if self is Side.LONG else Side.LONG


class Regime(str, Enum):
    STRONG_BULL = "strong_bull"
    WEAK_BULL = "weak_bull"
    STRONG_BEAR = "strong_bear"
    WEAK_BEAR = "weak_bear"
    RANGE = "range"
    HIGH_VOL = "high_vol"          # expansão de volatilidade sem direção clara
    ABNORMAL = "abnormal"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Target:
    price: float
    fraction: float   # fração da posição a realizar neste alvo


@dataclass(frozen=True)
class Signal:
    """Proposta de uma estratégia. Não é ordem: precisa passar pelo Master e pelo Risk."""

    strategy: str
    symbol: str
    side: Side
    strength: float                 # 0..1, qualidade estimada pelo próprio motor
    entry: float
    stop: float
    targets: tuple[Target, ...]
    atr: float
    timeframes: tuple[str, ...] = ()
    reasons: tuple[str, ...] = ()
    trailing_atr_mult: float = 0.0  # 0 → sem trailing
    breakeven_after_target: int = 1 # após atingir o alvo N, stop vai para break-even (0 = nunca)
    max_bars: int = 0               # 0 → sem limite de tempo
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def risk_per_unit(self) -> float:
        return abs(self.entry - self.stop)

    @property
    def reward_risk(self) -> float:
        if self.risk_per_unit <= 0 or not self.targets:
            return 0.0
        avg_target = sum(t.price * t.fraction for t in self.targets) / sum(t.fraction for t in self.targets)
        return abs(avg_target - self.entry) / self.risk_per_unit

    def validate(self) -> None:
        if self.entry <= 0 or self.stop <= 0:
            raise ValueError("preços devem ser positivos")
        if self.side is Side.LONG and not self.stop < self.entry:
            raise ValueError("stop de LONG deve ficar abaixo da entrada")
        if self.side is Side.SHORT and not self.stop > self.entry:
            raise ValueError("stop de SHORT deve ficar acima da entrada")
        for t in self.targets:
            if (t.price - self.entry) * self.side.value <= 0:
                raise ValueError("alvo do lado errado da entrada")
        if self.targets and abs(sum(t.fraction for t in self.targets) - 1.0) > 1e-6:
            raise ValueError("frações dos alvos devem somar 1")


@dataclass(frozen=True)
class Decision:
    symbol: str
    action: str                       # "OPEN" | "SKIP"
    reason: str
    signal: Signal | None = None
    score: float = 0.0
    regime: Regime = Regime.UNKNOWN
    considered: tuple[Signal, ...] = ()
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SizedOrder:
    """Resultado aprovado pelo Risk Engine."""

    signal: Signal
    qty: float
    leverage: int
    notional: float
    risk_amount: float
    margin: float
    est_liquidation_price: float
