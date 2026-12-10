"""Motor A — Trend Following & Momentum.

Duas entradas complementares, ambas a favor da tendência de contexto (1h/4h):
1. Pullback-continuação: em tendência (EMA20>EMA50, ADX>limiar), o preço toca a EMA20 nas
   últimas barras e retoma (fechamento acima da EMA20 com histograma MACD subindo).
2. Rompimento de momentum: fechamento além do canal Donchian(N) com volume relativo elevado.
Reversão de tendência é tratada como saída (cruzamento contra a EMA50 invalida a posição).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .. import indicators as ind
from ..core.types import Side, Signal, Target
from .base import Strategy, StrategyParams


@dataclass(frozen=True)
class TrendParams(StrategyParams):
    adx_min: float = 22.0
    pullback_lookback: int = 3
    donchian_n: int = 40
    breakout_rvol: float = 1.5
    stop_atr: float = 2.0
    target1_r: float = 1.5
    target2_r: float = 3.5
    target1_frac: float = 0.5
    trail_atr: float = 2.5
    min_mtf: float = 0.3


class TrendFollowing(Strategy):
    name = "trend_momentum"
    family = "A"
    context_tfs = ("1h", "4h", "1d")
    Params = TrendParams

    def _extra(self, feat: pd.DataFrame) -> pd.DataFrame:
        p: TrendParams = self.params
        dc = ind.donchian(feat, p.donchian_n)
        feat["dc_upper"], feat["dc_lower"] = dc["upper"], dc["lower"]
        touch_up = (feat["low"] <= feat["ema20"]).rolling(p.pullback_lookback, min_periods=1).max().astype(bool)
        touch_dn = (feat["high"] >= feat["ema20"]).rolling(p.pullback_lookback, min_periods=1).max().astype(bool)
        feat["pb_long"] = touch_up & (feat["close"] > feat["ema20"]) & (feat["macd_hist"] > feat["macd_hist"].shift(1))
        feat["pb_short"] = touch_dn & (feat["close"] < feat["ema20"]) & (feat["macd_hist"] < feat["macd_hist"].shift(1))
        return feat

    def signal_at(self, feat: pd.DataFrame, i: int, symbol: str) -> Signal | None:
        p: TrendParams = self.params
        r = self.row(feat, i)
        c, a, adx, mtf_s = r["close"], r["atr"], r["adx"], r["mtf_score"]
        if not self._ok(c, a, adx, r["ema20"], r["ema50"], r["dc_upper"], r["dc_lower"], r["macd_hist"]) or a <= 0:
            return None
        for side in (Side.LONG, Side.SHORT):
            s = side.value
            if mtf_s * s < p.min_mtf:
                continue
            local_trend = (r["ema20"] - r["ema50"]) * s > 0 and (c - r["ema50"]) * s > 0
            if not local_trend or adx < p.adx_min:
                continue
            pullback = bool(r["pb_long"] if side is Side.LONG else r["pb_short"])
            brk_level = r["dc_upper"] if side is Side.LONG else r["dc_lower"]
            breakout = (c - brk_level) * s > 0 and r["rvol"] >= p.breakout_rvol
            if not (pullback or breakout):
                continue
            risk = p.stop_atr * a
            stop = c - s * risk
            strength = float(np.clip(0.35 * min(adx / 50, 1) + 0.35 * min(abs(mtf_s), 1) + 0.3 * min(r["er"] if np.isfinite(r["er"]) else 0, 1), 0, 1))
            return Signal(
                strategy=self.id, symbol=symbol, side=side, strength=strength, entry=c, stop=stop,
                targets=(Target(c + s * p.target1_r * risk, p.target1_frac), Target(c + s * p.target2_r * risk, 1 - p.target1_frac)),
                atr=a, timeframes=(self.base_tf, *self.context_tfs),
                reasons=(("pullback EMA20" if pullback else "rompimento Donchian"), f"ADX={adx:.1f}", f"MTF={mtf_s:+.2f}"),
                trailing_atr_mult=p.trail_atr, breakeven_after_target=1,
                meta={"invalidation": float(r["ema50"]), "setup": "pullback" if pullback else "breakout"},
            )
        return None
