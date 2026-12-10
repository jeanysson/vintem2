"""Metodologia de validação contra overfitting e data leakage.

- Walk-forward (rolante ou ancorado): otimiza SOMENTE no treino, avalia no teste seguinte.
  O resultado OOS concatenado é o único usado para aprovação.
- K-fold temporal purgado com embargo (para modelos de ML).
- Sensibilidade de parâmetros (platô vs pico).
- Monte Carlo de trades (distribuição de drawdown).
- Deflated Sharpe Ratio (Bailey & López de Prado, 2014), que penaliza o nº de tentativas.
- Teste de superioridade Challenger vs Champion por bootstrap em blocos.
- Estresse de custos.
"""
from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field, replace
from typing import Callable, Iterable

import numpy as np
import pandas as pd
from scipy import stats

from ..backtest.engine import Backtester, BacktestConfig, BacktestResult
from ..config import CostModel, RiskLimits
from ..strategies.base import Strategy
from .metrics import daily_returns, summarize

EULER_GAMMA = 0.5772156649015329


# --------------------------------------------------------------------------- backtest helpers
def run_backtest(data: dict[str, pd.DataFrame], strategies: list[Strategy], cfg: BacktestConfig,
                 limits: RiskLimits = RiskLimits(), costs: CostModel = CostModel(),
                 funding: dict[str, pd.Series] | None = None) -> tuple[BacktestResult, dict]:
    res = Backtester(data, strategies, limits, costs, cfg, funding=funding).run()
    eq = res.equity if cfg.trade_start is None else res.equity[res.equity.index >= cfg.trade_start]
    return res, summarize(res.trades, eq)


def objective_default(m: dict) -> float:
    """Objetivo de otimização robusto: Sharpe penalizado por poucos trades e DD alto."""
    if m["trades"] < 20:
        return -np.inf
    return m["sharpe"] - 2.0 * max(0.0, m["max_drawdown"] - 0.15)


# --------------------------------------------------------------------------- walk-forward
@dataclass
class WFFold:
    train: tuple[pd.Timestamp, pd.Timestamp]
    test: tuple[pd.Timestamp, pd.Timestamp]
    best_params: dict
    train_metrics: dict
    test_metrics: dict
    n_trials: int


@dataclass
class WFResult:
    folds: list[WFFold]
    oos_trades: pd.DataFrame
    oos_equity: pd.Series
    oos_metrics: dict
    total_trials: int
    param_stability: dict = field(default_factory=dict)


def walk_forward(data: dict[str, pd.DataFrame], strategy: Strategy, grid: dict[str, list],
                 train_days: int = 120, test_days: int = 30, anchored: bool = False,
                 warmup_days: int = 15, base_cfg: BacktestConfig | None = None,
                 limits: RiskLimits = RiskLimits(), costs: CostModel = CostModel(),
                 objective: Callable[[dict], float] = objective_default) -> WFResult:
    base_cfg = base_cfg or BacktestConfig(use_master=False, learn=False)
    start = max(d.index[0] for d in data.values())
    end = min(d.index[-1] for d in data.values())
    keys = list(grid)
    combos = [dict(zip(keys, v)) for v in itertools.product(*[grid[k] for k in keys])] or [{}]
    folds: list[WFFold] = []
    oos_trades, oos_rets = [], []
    t0 = start + pd.Timedelta(days=warmup_days)
    while True:
        tr_start = start + pd.Timedelta(days=warmup_days) if anchored else t0
        tr_end = t0 + pd.Timedelta(days=train_days)
        te_end = tr_end + pd.Timedelta(days=test_days)
        if te_end > end:
            break
        def slice_(a: pd.Timestamp, b: pd.Timestamp) -> dict[str, pd.DataFrame]:
            lo = a - pd.Timedelta(days=warmup_days)
            return {s: d[(d.index >= lo) & (d.index < b)] for s, d in data.items()}
        best, best_val, best_m = None, -np.inf, {}
        for params in combos:
            st = strategy.with_params(**params)
            cfg = replace(base_cfg, trade_start=tr_start, trade_end=tr_end, warmup_bars=0)
            _, m = run_backtest(slice_(tr_start, tr_end), [st], cfg, limits, costs)
            v = objective(m)
            if v > best_val:
                best, best_val, best_m = params, v, m
        if best is None:
            best = combos[0]
        st = strategy.with_params(**best)
        cfg = replace(base_cfg, trade_start=tr_end, trade_end=te_end, warmup_bars=0)
        res, m = run_backtest(slice_(tr_end, te_end), [st], cfg, limits, costs)
        eq = res.equity[res.equity.index >= tr_end]
        oos_rets.append(eq.pct_change().dropna())
        oos_trades.append(res.trades.assign(fold=len(folds)))
        folds.append(WFFold((tr_start, tr_end), (tr_end, te_end), best, best_m, m, len(combos)))
        t0 = t0 + pd.Timedelta(days=test_days)
    if not folds:
        raise ValueError("histórico insuficiente para um fold de walk-forward")
    rets = pd.concat(oos_rets).sort_index()
    rets = rets[~rets.index.duplicated()]
    eq = base_cfg.initial_equity * (1 + rets).cumprod()
    trades = pd.concat(oos_trades, ignore_index=True)
    stability = {k: {"values": [f.best_params.get(k) for f in folds]} for k in keys}
    return WFResult(folds, trades, eq, summarize(trades, eq), len(combos) * len(folds), stability)


# --------------------------------------------------------------------------- CV purgada
def purged_kfold(n: int, k: int = 5, embargo: float = 0.01, label_horizon: int = 0) -> Iterable[tuple[np.ndarray, np.ndarray]]:
    """Índices (train, test) de K-fold temporal com purga dos `label_horizon` anteriores ao teste
    e embargo de `embargo`×n observações após o teste."""
    idx = np.arange(n)
    emb = int(math.ceil(n * embargo))
    for test in np.array_split(idx, k):
        lo, hi = test[0], test[-1]
        mask = np.ones(n, dtype=bool)
        mask[max(0, lo - label_horizon): min(n, hi + 1 + emb)] = False
        yield idx[mask], test


# --------------------------------------------------------------------------- sensibilidade
def sensitivity(data: dict[str, pd.DataFrame], strategy: Strategy, perturb: dict[str, list],
                cfg: BacktestConfig | None = None, limits: RiskLimits = RiskLimits(),
                costs: CostModel = CostModel()) -> pd.DataFrame:
    """Avalia a grade de vizinhos; uma estratégia robusta tem a maioria dos vizinhos lucrativa."""
    cfg = cfg or BacktestConfig(use_master=False, learn=False)
    keys = list(perturb)
    rows = []
    for vals in itertools.product(*[perturb[k] for k in keys]):
        params = dict(zip(keys, vals))
        _, m = run_backtest(data, [strategy.with_params(**params)], cfg, limits, costs)
        rows.append({**params, "net_return": m["net_return"], "pf": m["profit_factor"], "sharpe": m["sharpe"],
                     "mdd": m["max_drawdown"], "trades": m["trades"]})
    return pd.DataFrame(rows)


def plateau_score(sens: pd.DataFrame) -> float:
    return float((sens["net_return"] > 0).mean()) if len(sens) else 0.0


# --------------------------------------------------------------------------- Monte Carlo
def monte_carlo_drawdown(pnl: np.ndarray, initial_equity: float, n_sims: int = 2000, seed: int = 7) -> dict:
    """Reamostragem (bootstrap) da sequência de trades → distribuição do drawdown máximo."""
    rng = np.random.default_rng(seed)
    pnl = np.asarray(pnl, dtype=float)
    if len(pnl) == 0:
        return {"dd_p50": 0.0, "dd_p95": 0.0, "ruin_prob": 0.0}
    dds, ruin = np.empty(n_sims), 0
    for k in range(n_sims):
        path = initial_equity + np.cumsum(rng.choice(pnl, size=len(pnl), replace=True))
        path = np.concatenate([[initial_equity], path])
        peak = np.maximum.accumulate(path)
        dds[k] = np.max(1 - path / peak)
        ruin += path.min() <= initial_equity * 0.5
    return {"dd_p50": float(np.percentile(dds, 50)), "dd_p95": float(np.percentile(dds, 95)), "ruin_prob": ruin / n_sims}


# --------------------------------------------------------------------------- Deflated Sharpe
def expected_max_sharpe(n_trials: int, sr_var: float) -> float:
    if n_trials <= 1:
        return 0.0
    z1 = stats.norm.ppf(1 - 1 / n_trials)
    z2 = stats.norm.ppf(1 - 1 / (n_trials * math.e))
    return math.sqrt(sr_var) * ((1 - EULER_GAMMA) * z1 + EULER_GAMMA * z2)


def deflated_sharpe(returns: pd.Series, n_trials: int, sr_var_trials: float | None = None) -> float:
    """Probabilidade (0..1) de o Sharpe verdadeiro superar o máximo esperado por sorte entre
    `n_trials` tentativas. `returns` por período (não anualizado)."""
    r = np.asarray(returns, dtype=float)
    T = len(r)
    if T < 10 or r.std(ddof=1) == 0:
        return 0.0
    sr = r.mean() / r.std(ddof=1)
    skew = stats.skew(r)
    kurt = stats.kurtosis(r, fisher=False)
    var = sr_var_trials if sr_var_trials is not None else (1 + 0.5 * sr ** 2) / T
    sr0 = expected_max_sharpe(n_trials, var)
    denom = math.sqrt(max(1e-12, 1 - skew * sr + (kurt - 1) / 4 * sr ** 2))
    return float(stats.norm.cdf((sr - sr0) * math.sqrt(T - 1) / denom))


# --------------------------------------------------------------------------- Champion vs Challenger
def bootstrap_superiority(challenger: pd.Series, champion: pd.Series, n_boot: int = 5000,
                          block: int = 5, seed: int = 11) -> dict:
    """Bootstrap em blocos da diferença média de retornos diários (alinhados por data)."""
    df = pd.concat([challenger.rename("a"), champion.rename("b")], axis=1).dropna()
    d = (df["a"] - df["b"]).to_numpy()
    if len(d) < 2 * block:
        return {"mean_diff": 0.0, "ci_low": -np.inf, "ci_high": np.inf, "superior": False, "n": len(d)}
    rng = np.random.default_rng(seed)
    nb = int(math.ceil(len(d) / block))
    means = np.empty(n_boot)
    for k in range(n_boot):
        starts = rng.integers(0, len(d) - block + 1, size=nb)
        sample = np.concatenate([d[s:s + block] for s in starts])[: len(d)]
        means[k] = sample.mean()
    lo, hi = np.percentile(means, [2.5, 97.5])
    return {"mean_diff": float(d.mean()), "ci_low": float(lo), "ci_high": float(hi), "superior": bool(lo > 0), "n": len(d)}


# --------------------------------------------------------------------------- critérios de aprovação
@dataclass(frozen=True)
class ApprovalCriteria:
    min_trades: int = 100
    min_pf: float = 1.2
    min_dsr: float = 0.95
    max_dd: float = 0.15
    min_monthly_positive: float = 0.55
    min_regimes_profitable: int = 2
    min_plateau: float = 0.6
    max_mc_dd_p95: float = 0.25
    stressed_costs_pf: float = 1.0


def approve(oos: dict, dsr: float, plateau: float, mc: dict, stressed_pf: float,
            crit: ApprovalCriteria = ApprovalCriteria()) -> tuple[bool, list[str]]:
    fails = []
    if oos["trades"] < crit.min_trades:
        fails.append(f"trades OOS {oos['trades']} < {crit.min_trades}")
    if oos["profit_factor"] < crit.min_pf:
        fails.append(f"PF OOS {oos['profit_factor']:.2f} < {crit.min_pf}")
    if dsr < crit.min_dsr:
        fails.append(f"Deflated Sharpe {dsr:.2f} < {crit.min_dsr}")
    if oos["max_drawdown"] > crit.max_dd:
        fails.append(f"MaxDD OOS {oos['max_drawdown']:.1%} > {crit.max_dd:.0%}")
    if oos["monthly_positive_ratio"] < crit.min_monthly_positive:
        fails.append(f"meses positivos {oos['monthly_positive_ratio']:.0%} < {crit.min_monthly_positive:.0%}")
    good_regimes = sum(1 for v in oos.get("by_regime", {}).values() if v["pf"] > 1 and v["trades"] >= 10)
    if good_regimes < crit.min_regimes_profitable:
        fails.append(f"lucrativa em {good_regimes} regimes < {crit.min_regimes_profitable}")
    if plateau < crit.min_plateau:
        fails.append(f"platô de parâmetros {plateau:.0%} < {crit.min_plateau:.0%}")
    if mc.get("dd_p95", 1) > crit.max_mc_dd_p95:
        fails.append(f"DD Monte Carlo p95 {mc['dd_p95']:.1%} > {crit.max_mc_dd_p95:.0%}")
    if stressed_pf < crit.stressed_costs_pf:
        fails.append(f"PF com custos 2× {stressed_pf:.2f} < {crit.stressed_costs_pf}")
    return (not fails), fails


def stressed_costs(costs: CostModel, mult: float = 2.0) -> CostModel:
    return CostModel(maker_fee=costs.maker_fee * mult, taker_fee=costs.taker_fee * mult,
                     slippage_bps=costs.slippage_bps * mult, slippage_atr_frac=costs.slippage_atr_frac * mult,
                     apply_funding=costs.apply_funding)
