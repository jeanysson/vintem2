"""Métricas de desempenho — todas sobre resultados LÍQUIDOS."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd


def daily_returns(equity: pd.Series) -> pd.Series:
    d = equity.resample("1D").last().dropna()
    return d.pct_change().dropna()


def sharpe(returns: pd.Series, periods: int = 365) -> float:
    if len(returns) < 2 or returns.std(ddof=1) == 0:
        return 0.0
    return float(returns.mean() / returns.std(ddof=1) * math.sqrt(periods))


def sortino(returns: pd.Series, periods: int = 365) -> float:
    if len(returns) < 2:
        return 0.0
    downside = np.sqrt((np.minimum(returns, 0) ** 2).mean())
    if downside == 0:
        return 0.0
    return float(returns.mean() / downside * math.sqrt(periods))


def max_drawdown(equity: pd.Series) -> float:
    if equity.empty:
        return 0.0
    peak = equity.cummax()
    return float((1 - equity / peak).max())


def cagr(equity: pd.Series) -> float:
    if len(equity) < 2 or equity.iloc[0] <= 0:
        return 0.0
    years = (equity.index[-1] - equity.index[0]).total_seconds() / (365.25 * 86400)
    if years <= 0:
        return 0.0
    ratio = equity.iloc[-1] / equity.iloc[0]
    return float(ratio ** (1 / years) - 1) if ratio > 0 else -1.0


def profit_factor(pnl: pd.Series) -> float:
    gains, losses = pnl[pnl > 0].sum(), -pnl[pnl < 0].sum()
    if losses == 0:
        return float("inf") if gains > 0 else 0.0
    return float(gains / losses)


def summarize(trades: pd.DataFrame, equity: pd.Series) -> dict:
    """Relatório padrão de uma avaliação."""
    pnl = trades["net_pnl"] if len(trades) else pd.Series(dtype=float)
    dr = daily_returns(equity) if len(equity) > 1 else pd.Series(dtype=float)
    mdd = max_drawdown(equity)
    c = cagr(equity)
    monthly = equity.resample("ME").last().pct_change().dropna() if len(equity) > 1 else pd.Series(dtype=float)
    by_regime = {}
    if len(trades):
        for reg, g in trades.groupby("regime"):
            by_regime[reg] = {"trades": int(len(g)), "net_pnl": float(g["net_pnl"].sum()),
                              "pf": profit_factor(g["net_pnl"]), "avg_r": float(g["r_multiple"].mean())}
    return {
        "trades": int(len(trades)),
        "net_return": float(equity.iloc[-1] / equity.iloc[0] - 1) if len(equity) else 0.0,
        "gross_pnl": float(trades["gross_pnl"].sum()) if len(trades) else 0.0,
        "fees": float(trades["fees"].sum()) if len(trades) else 0.0,
        "funding": float(trades["funding"].sum()) if len(trades) else 0.0,
        "net_pnl": float(pnl.sum()),
        "win_rate": float((pnl > 0).mean()) if len(pnl) else 0.0,
        "profit_factor": profit_factor(pnl),
        "expectancy": float(pnl.mean()) if len(pnl) else 0.0,
        "expectancy_r": float(trades["r_multiple"].mean()) if len(trades) else 0.0,
        "sharpe": sharpe(dr),
        "sortino": sortino(dr),
        "max_drawdown": mdd,
        "cagr": c,
        "calmar": float(c / mdd) if mdd > 0 else 0.0,
        "monthly_positive_ratio": float((monthly > 0).mean()) if len(monthly) else 0.0,
        "months": int(len(monthly)),
        "by_regime": by_regime,
    }
