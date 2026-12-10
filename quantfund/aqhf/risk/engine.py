"""Risk Management Engine — autoridade superior a qualquer decisão da IA.

- Determinístico, sem ML. Guarda uma cópia própria e imutável de `RiskLimits`.
- `evaluate()` devolve `SizedOrder` aprovado ou motivo de veto.
- Circuit breakers com estados e regras de retomada. Breakers críticos (DRAWDOWN,
  RECONCILIATION, KILL_SWITCH) só são liberados por `reset(..., operator=True)`.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum

from ..config import CostModel, RiskLimits
from ..core.types import Side, Signal, SizedOrder
from ..exchange.filters import SymbolFilters


class Breaker(str, Enum):
    DAILY_LOSS = "daily_loss"
    DRAWDOWN = "drawdown"
    CONSECUTIVE_LOSSES = "consecutive_losses"
    CONNECTIVITY = "connectivity"
    DATA_INTEGRITY = "data_integrity"
    SPREAD = "spread"
    SLIPPAGE = "slippage"
    VOLATILITY = "volatility"
    EXECUTION_ERRORS = "execution_errors"
    RECONCILIATION = "reconciliation"
    KILL_SWITCH = "kill_switch"


CRITICAL = {Breaker.DRAWDOWN, Breaker.RECONCILIATION, Breaker.KILL_SWITCH}
COOLDOWN = {
    Breaker.CONSECUTIVE_LOSSES: timedelta(hours=12),
    Breaker.CONNECTIVITY: timedelta(minutes=5),
    Breaker.DATA_INTEGRITY: timedelta(minutes=5),
    Breaker.SPREAD: timedelta(minutes=15),
    Breaker.SLIPPAGE: timedelta(hours=1),
    Breaker.VOLATILITY: timedelta(hours=1),
    Breaker.EXECUTION_ERRORS: timedelta(hours=1),
}


@dataclass
class BreakerState:
    tripped: bool = False
    since: datetime | None = None
    detail: str = ""


@dataclass(frozen=True)
class OpenRisk:
    symbol: str
    side: Side
    notional: float
    risk_amount: float      # perda até o stop atual (0 se stop já protege lucro)
    margin: float = 0.0


@dataclass
class AccountState:
    equity: float
    available_margin: float
    positions: list[OpenRisk] = field(default_factory=list)


@dataclass(frozen=True)
class Verdict:
    approved: bool
    reason: str
    order: SizedOrder | None = None


def _utc(ts: datetime | None) -> datetime:
    return ts or datetime.now(timezone.utc)


class RiskEngine:
    def __init__(self, limits: RiskLimits, costs: CostModel = CostModel(), maint_margin_rate: float = 0.005) -> None:
        self._limits = limits.model_copy()          # cópia própria; frozen
        self.costs = costs
        self.mmr = maint_margin_rate
        self.breakers: dict[Breaker, BreakerState] = {b: BreakerState() for b in Breaker}
        self.peak_equity: float | None = None
        self.day_start_equity: float | None = None
        self.day: datetime | None = None
        self.consecutive_losses = 0
        self.execution_errors = 0
        self.events: list[dict] = []

    @property
    def limits(self) -> RiskLimits:
        return self._limits

    # ----------------------------------------------------------- breakers
    def trip(self, b: Breaker, detail: str, ts: datetime | None = None) -> None:
        st = self.breakers[b]
        if not st.tripped:
            st.tripped, st.since, st.detail = True, _utc(ts), detail
            self.events.append({"ts": _utc(ts).isoformat(), "breaker": b.value, "event": "TRIP", "detail": detail})

    def reset(self, b: Breaker, operator: bool = False, ts: datetime | None = None) -> bool:
        st = self.breakers[b]
        if not st.tripped:
            return True
        if b in CRITICAL and not operator:
            return False
        if not operator and b in COOLDOWN and st.since and _utc(ts) - st.since < COOLDOWN[b]:
            return False
        if b is Breaker.DRAWDOWN and operator:
            self.peak_equity = None  # operador assume novo patamar de referência
        if b is Breaker.CONSECUTIVE_LOSSES:
            self.consecutive_losses = 0
        if b is Breaker.EXECUTION_ERRORS:
            self.execution_errors = 0
        st.tripped, st.since, st.detail = False, None, ""
        self.events.append({"ts": _utc(ts).isoformat(), "breaker": b.value, "event": "RESET", "operator": operator})
        return True

    def auto_recover(self, ts: datetime | None = None, conditions_normal: set[Breaker] | None = None) -> None:
        """Libera breakers não críticos cujo cooldown passou e cuja condição foi normalizada.
        CONSECUTIVE_LOSSES depende só do tempo; os demais exigem confirmação em `conditions_normal`."""
        normal = conditions_normal or set()
        for b, st in self.breakers.items():
            if not st.tripped or b in CRITICAL or b is Breaker.DAILY_LOSS:
                continue
            if b is Breaker.CONSECUTIVE_LOSSES or b in normal:
                self.reset(b, operator=False, ts=ts)

    def active_breakers(self) -> list[str]:
        return [b.value for b, s in self.breakers.items() if s.tripped]

    def trading_allowed(self) -> bool:
        return not any(s.tripped for s in self.breakers.values())

    def kill_switch(self, detail: str = "acionado pelo operador", ts: datetime | None = None) -> str:
        self.trip(Breaker.KILL_SWITCH, detail, ts)
        return self._limits.kill_policy.value

    # ----------------------------------------------------------- eventos
    def update_equity(self, equity: float, ts: datetime | None = None) -> None:
        ts = _utc(ts)
        day = ts.replace(hour=0, minute=0, second=0, microsecond=0)
        if self.day is None or day > self.day:
            self.day, self.day_start_equity = day, equity
            if self.breakers[Breaker.DAILY_LOSS].tripped:
                st = self.breakers[Breaker.DAILY_LOSS]
                st.tripped, st.since, st.detail = False, None, ""
                self.events.append({"ts": ts.isoformat(), "breaker": "daily_loss", "event": "RESET", "operator": False})
        self.peak_equity = equity if self.peak_equity is None else max(self.peak_equity, equity)
        dd = 1 - equity / self.peak_equity if self.peak_equity > 0 else 0.0
        if dd >= self._limits.max_drawdown:
            self.trip(Breaker.DRAWDOWN, f"drawdown {dd:.2%} ≥ {self._limits.max_drawdown:.2%}", ts)
        dl = 1 - equity / self.day_start_equity if self.day_start_equity else 0.0
        if dl >= self._limits.max_daily_loss:
            self.trip(Breaker.DAILY_LOSS, f"perda diária {dl:.2%} ≥ {self._limits.max_daily_loss:.2%}", ts)

    def on_trade_closed(self, net_pnl: float, ts: datetime | None = None) -> None:
        self.consecutive_losses = self.consecutive_losses + 1 if net_pnl < 0 else 0
        if self.consecutive_losses >= self._limits.max_consecutive_losses:
            self.trip(Breaker.CONSECUTIVE_LOSSES, f"{self.consecutive_losses} perdas consecutivas", ts)

    def on_execution(self, expected_price: float, fill_price: float, side: Side, ts: datetime | None = None) -> None:
        slip_bps = (fill_price - expected_price) / expected_price * 1e4 * side.value
        if slip_bps > self._limits.max_slippage_bps:
            self.trip(Breaker.SLIPPAGE, f"slippage {slip_bps:.1f}bps", ts)

    def on_execution_error(self, detail: str, ts: datetime | None = None) -> None:
        self.execution_errors += 1
        if self.execution_errors >= self._limits.max_execution_errors:
            self.trip(Breaker.EXECUTION_ERRORS, detail, ts)

    def check_spread(self, spread_bps: float, ts: datetime | None = None) -> bool:
        if spread_bps > self._limits.max_spread_bps:
            self.trip(Breaker.SPREAD, f"spread {spread_bps:.1f}bps", ts)
            return False
        return True

    # ----------------------------------------------------------- métricas de carteira
    def drawdown(self, equity: float) -> float:
        return 1 - equity / self.peak_equity if self.peak_equity else 0.0

    def daily_loss(self, equity: float) -> float:
        return 1 - equity / self.day_start_equity if self.day_start_equity else 0.0

    def liquidation_price(self, entry: float, side: Side, leverage: int) -> float:
        """Aproximação para margem ISOLATED com taxa de manutenção fixa (tier 1).
        Em produção usar os brackets de `/fapi/v1/leverageBracket`."""
        if side is Side.LONG:
            return entry * (1 - 1 / leverage + self.mmr)
        return entry * (1 + 1 / leverage - self.mmr)

    # ----------------------------------------------------------- avaliação
    def evaluate(self, sig: Signal, account: AccountState, filters: SymbolFilters,
                 correlations: dict[str, float] | None = None, size_factor: float = 1.0,
                 ts: datetime | None = None) -> Verdict:
        L = self._limits
        correlations = correlations or {}
        if not self.trading_allowed():
            return Verdict(False, f"circuit breakers ativos: {', '.join(self.active_breakers())}")
        try:
            sig.validate()
        except ValueError as e:
            return Verdict(False, f"sinal inválido: {e}")
        cost_rt = sig.entry * (2 * self.costs.taker_fee + 2 * self.costs.slippage_bps / 1e4) + 2 * self.costs.slippage_atr_frac * sig.atr
        reward = abs(sum(t.price * t.fraction for t in sig.targets) - sig.entry) - cost_rt
        net_rr = reward / (sig.risk_per_unit + cost_rt)
        if net_rr < L.min_reward_risk:
            return Verdict(False, f"R:R líquido {net_rr:.2f} abaixo do piso {L.min_reward_risk}")
        eq = account.equity
        if eq <= 0:
            return Verdict(False, "patrimônio não positivo")
        if len(account.positions) >= L.max_positions:
            return Verdict(False, f"máximo de {L.max_positions} posições atingido")
        same = [p for p in account.positions if p.symbol == sig.symbol]
        if any(p.side is not sig.side for p in same):
            return Verdict(False, "posição oposta aberta no mesmo ativo (sem hedge)")
        if same:
            return Verdict(False, "já existe posição no ativo; reforço só via gestor de posição")

        # orçamento de risco
        base_risk = eq * L.risk_per_trade * max(0.0, min(1.0, size_factor))
        budget_daily = eq * L.max_daily_loss - max(0.0, (self.day_start_equity or eq) - eq) - sum(p.risk_amount for p in account.positions)
        budget_dd = (self.peak_equity or eq) * (1 - L.max_drawdown)
        budget_dd = eq - budget_dd - sum(p.risk_amount for p in account.positions)
        cluster = [p for p in account.positions if p.side is sig.side and correlations.get(p.symbol, 0.0) >= L.max_correlation]
        budget_cluster = eq * L.max_cluster_risk - sum(p.risk_amount for p in cluster)
        risk_amount = min(base_risk, budget_daily, budget_dd, budget_cluster, eq * L.max_risk_per_symbol)
        if risk_amount < 0.5 * base_risk:
            which = min((("perda diária", budget_daily), ("drawdown", budget_dd), ("cluster correlacionado", budget_cluster)), key=lambda x: x[1])
            return Verdict(False, f"orçamento de risco insuficiente ({which[0]}: {which[1]:.2f})")

        # quantidade a partir do stop + custos esperados
        stop_dist = sig.risk_per_unit
        cost_unit = sig.entry * (2 * self.costs.taker_fee + 2 * self.costs.slippage_bps / 1e4) + 2 * self.costs.slippage_atr_frac * sig.atr
        qty = risk_amount / (stop_dist + cost_unit)

        # exposição bruta
        gross_now = sum(p.notional for p in account.positions)
        gross_room = eq * L.max_gross_exposure - gross_now
        if gross_room <= 0:
            return Verdict(False, "exposição bruta máxima atingida")
        qty = min(qty, gross_room / sig.entry)

        # alavancagem dinâmica: maior permitida pelo buffer de liquidação, nunca > máximo
        stop_pct = stop_dist / sig.entry
        lev_cap_liq = 1.0 / (L.liquidation_buffer * stop_pct + self.mmr)
        leverage = int(max(1, min(L.max_leverage, math.floor(lev_cap_liq))))
        # usa a MENOR alavancagem que cabe na margem disponível (mais margem = liquidação mais distante)
        notional = qty * sig.entry
        needed_lev = math.ceil(notional / max(account.available_margin * 0.95, 1e-9))
        if needed_lev > leverage:
            qty = account.available_margin * 0.95 * leverage / sig.entry
        else:
            leverage = max(1, needed_lev)

        q = filters.round_qty(qty)
        ok, why = filters.valid_qty(q, sig.entry)
        if not ok:
            return Verdict(False, f"tamanho inválido após filtros: {why}")
        qty = float(q)
        notional = qty * sig.entry
        margin = notional / leverage
        liq = self.liquidation_price(sig.entry, sig.side, leverage)
        if (liq - sig.stop) * sig.side.value >= 0:
            return Verdict(False, "preço de liquidação antes do stop")
        actual_risk = qty * (stop_dist + cost_unit)
        if actual_risk > eq * L.max_risk_per_symbol + 1e-9:
            return Verdict(False, "risco por ativo excede o limite")
        return Verdict(True, "aprovado", SizedOrder(sig, qty, leverage, notional, actual_risk, margin, liq))

    def approve_scale_in(self, current: OpenRisk, add_risk: float, account: AccountState, in_profit: bool) -> Verdict:
        """Reforço: somente em posição vencedora e sem ultrapassar limites. Nunca martingale."""
        if not in_profit:
            return Verdict(False, "reforço proibido em posição perdedora")
        if not self.trading_allowed():
            return Verdict(False, "circuit breakers ativos")
        total = current.risk_amount + add_risk
        if total > account.equity * self._limits.max_risk_per_symbol:
            return Verdict(False, "reforço excederia risco por ativo")
        return Verdict(True, "reforço aprovado")

    def stress(self, account: AccountState, betas: dict[str, float], shock: float = -0.10) -> float:
        """Perda estimada (fração do patrimônio) para choque `shock` em BTC propagado por beta."""
        pnl = sum(p.notional * p.side.value * shock * betas.get(p.symbol, 1.0) for p in account.positions)
        return -pnl / account.equity if account.equity else 0.0
