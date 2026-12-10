"""Motor B — Mean Reversion.

Opera desvios estatísticos extremos (z-score / fora das Bandas de Bollinger / RSI extremo)
SOMENTE quando o contexto superior não está em tendência forte (ADX 1h abaixo do limiar) —
reversão contra tendência forte é a principal fonte de perdas desta família.
Gatilho exige barra de rejeição (fechamento na direção da reversão) ou divergência confirmada.
Alvo principal: retorno à média (BB mid / VWAP). Saída por tempo se a reversão não ocorrer.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .. import indicators as ind
from ..core.types import Side, Signal, Target
from .base import Strategy, StrategyParams


@dataclass(frozen=True)
class MeanRevParams(StrategyParams):
    z_entry: float = 2.2
    rsi_low: float = 28.0
    rsi_high: float = 72.0
    ctx_adx_max: float = 25.0
    stop_atr: float = 0.5            # stop além do extremo estrutural (mínima/máxima recente)
    target1_frac: float = 0.6
    target2_overshoot: float = 0.5   # alvo 2 = média + 50% do desvio de volta
    max_bars: int = 32
    extreme_lookback: int = 3        # extremo pode ter ocorrido nas últimas N barras


class MeanReversion(Strategy):
    name = "mean_reversion"
    family = "B"
    context_tfs = ("1h", "4h")
    Params = MeanRevParams

    def _extra(self, feat: pd.DataFrame) -> pd.DataFrame:
        dv = ind.divergence(feat["close"], feat["rsi"], feat)
        feat["div_bull"] = dv["bullish"].rolling(3, min_periods=1).max().astype(bool)
        feat["div_bear"] = dv["bearish"].rolling(3, min_periods=1).max().astype(bool)
        n = self.params.extreme_lookback
        feat["z_min"] = feat["z"].rolling(n, min_periods=1).min()
        feat["z_max"] = feat["z"].rolling(n, min_periods=1).max()
        feat["rsi_min"] = feat["rsi"].rolling(n, min_periods=1).min()
        feat["rsi_max"] = feat["rsi"].rolling(n, min_periods=1).max()
        feat["low_min"] = feat["low"].rolling(n, min_periods=1).min()
        feat["high_max"] = feat["high"].rolling(n, min_periods=1).max()
        feat["prev_close"] = feat["close"].shift(1)
        return feat

    def signal_at(self, feat: pd.DataFrame, i: int, symbol: str) -> Signal | None:
        p: MeanRevParams = self.params
        r = self.row(feat, i)
        c, a, z, rsi, mid = r["close"], r["atr"], r["z"], r["rsi"], r["bb_mid"]
        ctx_adx = r.get("1h_adx", np.nan)
        if not self._ok(c, a, z, rsi, mid, ctx_adx) or a <= 0:
            return None
        if ctx_adx >= p.ctx_adx_max:
            return None
        rejection_up = r["close"] > r["open"] and r["close"] > r["prev_close"]
        rejection_dn = r["close"] < r["open"] and r["close"] < r["prev_close"]
        if r["z_min"] <= -p.z_entry and r["rsi_min"] <= p.rsi_low and z < 0 and (rejection_up or r["div_bull"]):
            side = Side.LONG
        elif r["z_max"] >= p.z_entry and r["rsi_max"] >= p.rsi_high and z > 0 and (rejection_dn or r["div_bear"]):
            side = Side.SHORT
        else:
            return None
        s = side.value
        extreme = r["low_min"] if side is Side.LONG else r["high_max"]
        zx = r["z_min"] if side is Side.LONG else r["z_max"]
        stop = min(extreme, c) - p.stop_atr * a if side is Side.LONG else max(extreme, c) + p.stop_atr * a
        dist_to_mean = (mid - c) * s
        if dist_to_mean <= 0:
            return None
        t1 = mid
        t2 = mid + s * p.target2_overshoot * dist_to_mean
        div = bool(r["div_bull"] if side is Side.LONG else r["div_bear"])
        strength = float(np.clip(0.4 * min((abs(zx) - p.z_entry) / 1.5 + 0.3, 1) + 0.3 * (1 - ctx_adx / p.ctx_adx_max) + 0.3 * (1.0 if div else 0.4), 0, 1))
        return Signal(
            strategy=self.id, symbol=symbol, side=side, strength=strength, entry=c, stop=stop,
            targets=(Target(t1, p.target1_frac), Target(t2, 1 - p.target1_frac)),
            atr=a, timeframes=(self.base_tf, "1h"),
            reasons=(f"z extremo={zx:+.2f}", f"RSI={rsi:.0f}", f"ADX1h={ctx_adx:.0f}", "divergência" if div else "barra de rejeição"),
            trailing_atr_mult=0.0, breakeven_after_target=1, max_bars=p.max_bars,
            meta={"setup": "zscore_reversion", "divergence": div},
        )
