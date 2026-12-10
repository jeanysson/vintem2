"""Regime Detector — classificação do mercado com regras estatísticas observáveis.

Features (todas causais):
- ADX(14) e Efficiency Ratio(20): força/qualidade de tendência.
- Inclinação da EMA50 normalizada pelo ATR: direção.
- Percentil da volatilidade realizada (janela longa): vol alta/baixa.
- Choque: |retorno da barra| / ATR anterior — detecta mercado anormal (gaps, wicks extremos).

A classificação é transparente para que o Master e o dashboard possam explicá-la.
Um classificador de ML (HMM/GMM) é planejado como Challenger na Etapa 6.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .core.types import Regime
from . import indicators as ind


@dataclass(frozen=True)
class RegimeParams:
    adx_strong: float = 25.0
    adx_range: float = 20.0
    er_strong: float = 0.30
    er_range: float = 0.20
    vol_window: int = 500
    vol_min_periods: int = 200
    vol_high_pct: float = 0.85
    vol_low_pct: float = 0.20
    shock_atr_mult: float = 4.0
    shock_lookback: int = 6
    slope_bars: int = 10


def regime_features(df: pd.DataFrame, p: RegimeParams = RegimeParams()) -> pd.DataFrame:
    out = pd.DataFrame(index=df.index)
    a = ind.adx(df, 14)
    out["adx"] = a["adx"]
    out["er"] = ind.efficiency_ratio(df["close"], 20)
    atr = ind.atr(df, 14)
    e50 = ind.ema(df["close"], 50)
    out["slope"] = (e50 - e50.shift(p.slope_bars)) / (atr * p.slope_bars)
    out["above_ema"] = np.sign(df["close"] - e50)
    rv = ind.realized_vol(df["close"], 20, periods_per_year=1.0)
    out["vol_pct"] = ind.percentile_rank(rv, p.vol_window, p.vol_min_periods)   # janela fixa: causal
    shock = (df["close"] - df["close"].shift(1)).abs() / atr.shift(1)
    out["shock"] = shock.rolling(p.shock_lookback, min_periods=1).max()
    return out


def classify(df: pd.DataFrame, p: RegimeParams = RegimeParams()) -> pd.DataFrame:
    """Retorna features + coluna `regime` (valores `Regime`) e `vol_state` (low/normal/high)."""
    f = regime_features(df, p)
    regime = np.full(len(f), Regime.UNKNOWN.value, dtype=object)
    adx, er, slope, above, volp, shock = (f[c].to_numpy() for c in ("adx", "er", "slope", "above_ema", "vol_pct", "shock"))
    for i in range(len(f)):
        if np.isnan(adx[i]) or np.isnan(er[i]) or np.isnan(slope[i]) or np.isnan(volp[i]):
            continue
        if shock[i] >= p.shock_atr_mult:
            regime[i] = Regime.ABNORMAL.value
            continue
        trending = adx[i] >= p.adx_strong and er[i] >= p.er_strong
        ranging = adx[i] < p.adx_range and er[i] < p.er_range
        up = slope[i] > 0 and above[i] > 0
        dn = slope[i] < 0 and above[i] < 0
        if trending and up:
            regime[i] = Regime.STRONG_BULL.value
        elif trending and dn:
            regime[i] = Regime.STRONG_BEAR.value
        elif volp[i] >= p.vol_high_pct and not (up or dn):
            regime[i] = Regime.HIGH_VOL.value
        elif ranging:
            regime[i] = Regime.RANGE.value
        elif up:
            regime[i] = Regime.WEAK_BULL.value
        elif dn:
            regime[i] = Regime.WEAK_BEAR.value
        else:
            regime[i] = Regime.RANGE.value
    f["regime"] = regime
    f["vol_state"] = np.where(f["vol_pct"] >= p.vol_high_pct, "high", np.where(f["vol_pct"] <= p.vol_low_pct, "low", "normal"))
    f.loc[f["vol_pct"].isna(), "vol_state"] = "unknown"
    return f


def current_regime(df: pd.DataFrame, p: RegimeParams = RegimeParams()) -> tuple[Regime, dict]:
    f = classify(df, p)
    last = f.iloc[-1]
    return Regime(last["regime"]), {k: (float(last[k]) if k not in ("regime", "vol_state") else last[k]) for k in f.columns}
