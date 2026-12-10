"""Motor D — AI Master Decision.

Recebe os sinais dos motores para UM ativo e decide OPEN ou SKIP com justificativa.

Componentes:
- Afinidade estratégia×regime (prior estrutural, documentado e auditável).
- `PerformanceTracker`: aprendizado online por (família, regime) — posterior Beta da taxa de
  acerto e média encolhida (shrinkage) do R-múltiplo líquido. Estratégias que deterioram num
  regime perdem peso automaticamente; com poucos dados o peso volta ao prior.
- Filtro de custos: R:R líquido de taxas+slippage deve superar o mínimo do Risk.
- Conflito: sinais opostos com scores próximos → não opera.
- Fator de confluência MTF e de liquidez/execução.

O Master NÃO dimensiona risco nem altera limites; ele só ordena oportunidades. O Risk Engine
tem a palavra final.
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field

from scipy import stats

from .config import CostModel
from .core.types import Decision, Regime, Side, Signal
from .mtf import confluence_for

# Afinidade (prior): quão adequado é cada motor em cada regime. 0 = proibido.
AFFINITY: dict[Regime, dict[str, float]] = {
    Regime.STRONG_BULL: {"A": 1.0, "B": 0.2, "C": 0.6},
    Regime.STRONG_BEAR: {"A": 1.0, "B": 0.2, "C": 0.6},
    Regime.WEAK_BULL:   {"A": 0.7, "B": 0.6, "C": 0.6},
    Regime.WEAK_BEAR:   {"A": 0.7, "B": 0.6, "C": 0.6},
    Regime.RANGE:       {"A": 0.2, "B": 1.0, "C": 0.7},
    Regime.HIGH_VOL:    {"A": 0.4, "B": 0.2, "C": 0.9},
    Regime.ABNORMAL:    {"A": 0.0, "B": 0.0, "C": 0.0},
    Regime.UNKNOWN:     {"A": 0.0, "B": 0.0, "C": 0.0},
}


def family_of(strategy_id: str) -> str:
    from .strategies import REGISTRY
    name = strategy_id.split("@")[0]
    cls = REGISTRY.get(name)
    return cls.family if cls else "?"


@dataclass
class _Stats:
    wins: int = 0
    losses: int = 0
    sum_r: float = 0.0
    n: int = 0


@dataclass
class PerformanceTracker:
    prior_strength: float = 20.0       # nº de trades "fictícios" do prior (shrinkage)
    prior_r: float = 0.0               # expectativa a priori neutra
    stats: dict[tuple[str, str], _Stats] = field(default_factory=lambda: defaultdict(_Stats))

    def record(self, family: str, regime: Regime, r_multiple: float) -> None:
        s = self.stats[(family, regime.value)]
        s.n += 1
        s.sum_r += r_multiple
        if r_multiple > 0:
            s.wins += 1
        else:
            s.losses += 1

    def expected_r(self, family: str, regime: Regime) -> float:
        s = self.stats.get((family, regime.value), _Stats())
        return (s.sum_r + self.prior_strength * self.prior_r) / (s.n + self.prior_strength)

    def win_prob(self, family: str, regime: Regime, quantile: float = 0.5) -> float:
        """Posterior Beta(1+w, 1+l). quantile<0.5 dá estimativa conservadora."""
        s = self.stats.get((family, regime.value), _Stats())
        return float(stats.beta.ppf(quantile, 1 + s.wins, 1 + s.losses))

    def factor(self, family: str, regime: Regime) -> float:
        """Multiplicador de peso em [0.25, 1.5]; 1.0 quando não há evidência."""
        return float(min(1.5, max(0.25, 1.0 + self.expected_r(family, regime))))

    def snapshot(self) -> dict:
        return {f"{k[0]}|{k[1]}": {"n": v.n, "wins": v.wins, "avg_r": v.sum_r / v.n if v.n else 0.0}
                for k, v in self.stats.items()}


@dataclass(frozen=True)
class MasterParams:
    min_score: float = 0.30
    conflict_margin: float = 0.8      # segundo melhor oposto ≥ 80% do melhor → conflito
    min_net_rr: float = 1.0                                   # piso; nunca abaixo do piso do Risk
    min_net_rr_by_family: tuple[tuple[str, float], ...] = (("A", 1.5), ("B", 1.0), ("C", 1.5))
    max_spread_bps: float = 8.0

    def rr_floor(self, family: str) -> float:
        return max(self.min_net_rr, dict(self.min_net_rr_by_family).get(family, self.min_net_rr))


class AIMaster:
    def __init__(self, params: MasterParams = MasterParams(), costs: CostModel = CostModel(),
                 tracker: PerformanceTracker | None = None) -> None:
        self.p = params
        self.costs = costs
        self.tracker = tracker or PerformanceTracker()

    def net_reward_risk(self, sig: Signal, spread_bps: float = 0.0) -> float:
        cost_per_unit = sig.entry * (2 * self.costs.taker_fee + 2 * self.costs.slippage_bps / 1e4 + spread_bps / 1e4) \
            + 2 * self.costs.slippage_atr_frac * sig.atr
        avg_t = sum(t.price * t.fraction for t in sig.targets)
        reward = abs(avg_t - sig.entry) - cost_per_unit
        return reward / (sig.risk_per_unit + cost_per_unit) if sig.risk_per_unit > 0 else 0.0

    def decide(self, symbol: str, signals: list[Signal], regime: Regime, mtf_score: float = 0.0,
               liquidity_factor: float = 1.0, spread_bps: float = 0.0) -> Decision:
        if regime in (Regime.ABNORMAL, Regime.UNKNOWN):
            return Decision(symbol, "SKIP", f"regime {regime.value}: não operar", regime=regime, considered=tuple(signals))
        if not signals:
            return Decision(symbol, "SKIP", "nenhum sinal", regime=regime)
        if spread_bps > self.p.max_spread_bps:
            return Decision(symbol, "SKIP", f"spread {spread_bps:.1f}bps acima do limite", regime=regime, considered=tuple(signals))

        scored: list[tuple[float, Signal, dict]] = []
        rejected: list[str] = []
        for sig in signals:
            try:
                sig.validate()
            except ValueError as e:
                rejected.append(f"{sig.strategy}: inválido ({e})")
                continue
            fam = family_of(sig.strategy)
            aff = AFFINITY[regime].get(fam, 0.0)
            nrr = self.net_reward_risk(sig, spread_bps)
            floor = self.p.rr_floor(fam)
            if nrr < floor:
                rejected.append(f"{sig.strategy}: R:R líquido {nrr:.2f} < {floor}")
                continue
            if aff <= 0:
                rejected.append(f"{sig.strategy}: incompatível com regime {regime.value}")
                continue
            perf = self.tracker.factor(fam, regime)
            conf = confluence_for(sig.side, mtf_score)
            rr_bonus = min(1.0, 0.6 + 0.1 * nrr)
            score = sig.strength * aff * perf * (0.5 + 0.5 * conf) * rr_bonus * liquidity_factor
            scored.append((score, sig, {"affinity": aff, "perf": perf, "confluence": conf, "net_rr": nrr,
                                        "win_prob_posterior": self.tracker.win_prob(fam, regime)}))

        if not scored:
            return Decision(symbol, "SKIP", "; ".join(rejected) or "sem sinais válidos", regime=regime,
                            considered=tuple(signals), detail={"rejected": rejected})
        scored.sort(key=lambda x: x[0], reverse=True)
        best_score, best, info = scored[0]
        opposite = [s for s in scored[1:] if s[1].side is not best.side]
        if opposite and opposite[0][0] >= self.p.conflict_margin * best_score:
            return Decision(symbol, "SKIP", f"conflito: {best.strategy} {best.side.name} vs {opposite[0][1].strategy} {opposite[0][1].side.name}",
                            score=best_score, regime=regime, considered=tuple(signals))
        if best_score < self.p.min_score:
            return Decision(symbol, "SKIP", f"score {best_score:.2f} < mínimo {self.p.min_score}", score=best_score,
                            regime=regime, considered=tuple(signals), detail={"best": best.strategy, **info})
        reason = f"{best.strategy} {best.side.name} | regime={regime.value} | " + ", ".join(best.reasons)
        return Decision(symbol, "OPEN", reason, signal=best, score=best_score, regime=regime,
                        considered=tuple(signals), detail={**info, "rejected": rejected})

    def size_factor(self, score: float) -> float:
        """Escala do risco base em [0.5, 1.0] conforme convicção. Nunca > 1: o teto é do Risk."""
        return float(min(1.0, max(0.5, 0.5 + score)))

    def learn(self, strategy_id: str, regime: Regime, r_multiple: float) -> None:
        if math.isfinite(r_multiple):
            self.tracker.record(family_of(strategy_id), regime, r_multiple)
