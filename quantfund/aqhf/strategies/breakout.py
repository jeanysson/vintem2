"""Motor C — Volatility & Breakout.

Compressão → expansão: exige que a largura das Bandas de Bollinger tenha estado no percentil
inferior recente (squeeze) e então um fechamento fora da consolidação (Donchian) com volume
atípico e barra de amplitude acima do ATR. Falso rompimento: se o preço fechar de volta dentro
da faixa rompida, a posição é invalidada (meta.invalidation) — tratado pelo gestor de posição.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .. import indicators as ind
from ..core.types import Side, Signal, Target
from .base import Strategy, StrategyParams


@dataclass(frozen=True)
class BreakoutParams(StrategyParams):
    squeeze_window: int = 120
    squeeze_pct: float = 0.20
    squeeze_recent: int = 12
    range_n: int = 24
    rvol_min: float = 1.8
    range_atr_min: float = 1.0
    stop_atr: float = 1.5
    target1_r: float = 2.0
    target2_r: float = 4.0
    target1_frac: float = 0.4
    trail_atr: float = 2.0
    max_bars: int = 48


class VolatilityBreakout(Strategy):
    name = "vol_breakout"
    family = "C"
    context_tfs = ("1h", "4h")
    Params = BreakoutParams

    def _extra(self, feat: pd.DataFrame) -> pd.DataFrame:
        p: BreakoutParams = self.params
        wp = ind.percentile_rank(feat["bb_width"], p.squeeze_window)
        feat["squeeze"] = (wp <= p.squeeze_pct).shift(1).rolling(p.squeeze_recent, min_periods=1).max().fillna(0).astype(bool)
        dc = ind.donchian(feat, p.range_n)
        feat["rng_upper"], feat["rng_lower"] = dc["upper"], dc["lower"]
        feat["bar_range_atr"] = (feat["high"] - feat["low"]) / feat["atr"].shift(1)
        return feat

    def signal_at(self, feat: pd.DataFrame, i: int, symbol: str) -> Signal | None:
        p: BreakoutParams = self.params
        r = self.row(feat, i)
        c, a, up, lo = r["close"], r["atr"], r["rng_upper"], r["rng_lower"]
        if not self._ok(c, a, up, lo, r["rvol"], r["bar_range_atr"]) or a <= 0 or not r["squeeze"]:
            return None
        if r["rvol"] < p.rvol_min or r["bar_range_atr"] < p.range_atr_min:
            return None
        if c > up:
            side, level = Side.LONG, up
        elif c < lo:
            side, level = Side.SHORT, lo
        else:
            return None
        s = side.value
        # contexto: não romper contra tendência forte de 4h
        if r.get("4h_dir", 0) * s < 0 and r.get("4h_adx", 0) >= 25:
            return None
        risk = p.stop_atr * a
        stop = c - s * risk
        strength = float(np.clip(0.4 * min(r["rvol"] / (2 * p.rvol_min), 1) + 0.3 * min(r["bar_range_atr"] / 2.5, 1)
                                 + 0.3 * (0.5 + 0.5 * s * r.get("mtf_score", 0)), 0, 1))
        return Signal(
            strategy=self.id, symbol=symbol, side=side, strength=strength, entry=c, stop=stop,
            targets=(Target(c + s * p.target1_r * risk, p.target1_frac), Target(c + s * p.target2_r * risk, 1 - p.target1_frac)),
            atr=a, timeframes=(self.base_tf, "1h", "4h"),
            reasons=("squeeze BB", f"RVOL={r['rvol']:.1f}", f"range={r['bar_range_atr']:.1f}×ATR"),
            trailing_atr_mult=p.trail_atr, breakeven_after_target=1, max_bars=p.max_bars,
            meta={"invalidation": float(level), "setup": "squeeze_breakout"},
        )
