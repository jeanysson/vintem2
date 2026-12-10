"""Multi-Timeframe Engine.

Convenção de índice: horário de ABERTURA do candle (como a Binance). Um candle superior que
abre em T com duração D só fica disponível para a barra base cuja abertura é >= T + D - d_base
(isto é, quando a última barra base que o compõe fechou). Candles superiores incompletos são
descartados. Isso elimina look-ahead na combinação de timeframes.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import indicators as ind
from .core.types import Side

TF = {"1m": "1min", "5m": "5min", "15m": "15min", "30m": "30min", "1h": "1h", "2h": "2h", "4h": "4h", "1d": "1D"}

# peso de cada timeframe na confluência direcional (função definida no requisito)
DEFAULT_WEIGHTS = {"15m": 0.15, "1h": 0.30, "4h": 0.35, "1d": 0.20}


def resample(df: pd.DataFrame, tf: str, base_tf: str = "5m") -> pd.DataFrame:
    rule = TF[tf]
    agg = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    extra = {c: "sum" for c in ("quote_volume", "taker_buy_volume") if c in df.columns}
    out = df.resample(rule, label="left", closed="left").agg({**agg, **extra})
    counts = df["close"].resample(rule, label="left", closed="left").count()
    expected = int(pd.Timedelta(rule) / pd.Timedelta(TF[base_tf]))
    return out[counts == expected].dropna(subset=["close"])


def align(base: pd.DataFrame, higher: pd.DataFrame, tf: str, base_tf: str = "5m", prefix: str | None = None) -> pd.DataFrame:
    """Projeta colunas do timeframe superior sobre o índice base sem look-ahead."""
    prefix = prefix or f"{tf}_"
    h = higher.copy()
    h["_avail"] = h.index + pd.Timedelta(TF[tf]) - pd.Timedelta(TF[base_tf])
    h = h.reset_index(drop=True).sort_values("_avail")
    left = pd.DataFrame({"_t": base.index})
    merged = pd.merge_asof(left, h, left_on="_t", right_on="_avail", direction="backward")
    merged.index = base.index
    return merged.drop(columns=["_t", "_avail"]).add_prefix(prefix)


def build_frames(base: pd.DataFrame, tfs: tuple[str, ...] = ("15m", "1h", "4h", "1d"), base_tf: str = "5m") -> dict[str, pd.DataFrame]:
    """Retorna {tf: DataFrame com features padrão} incluindo o base."""
    frames = {base_tf: ind.add_standard(base)}
    for tf in tfs:
        frames[tf] = ind.add_standard(resample(base, tf, base_tf))
    return frames


def trend_direction(f: pd.DataFrame) -> pd.Series:
    """+1 alta, -1 baixa, 0 indefinido — por EMA20/EMA50 e posição do preço."""
    up = (f["ema20"] > f["ema50"]) & (f["close"] > f["ema50"])
    dn = (f["ema20"] < f["ema50"]) & (f["close"] < f["ema50"])
    return pd.Series(np.where(up, 1, np.where(dn, -1, 0)), index=f.index).where(f["ema50"].notna(), 0)


def confluence(base: pd.DataFrame, frames: dict[str, pd.DataFrame], weights: dict[str, float] = DEFAULT_WEIGHTS, base_tf: str = "5m") -> pd.Series:
    """Score direcional em [-1, 1] alinhado ao índice base (média ponderada das direções)."""
    total = pd.Series(0.0, index=base.index)
    wsum = 0.0
    for tf, w in weights.items():
        if tf not in frames:
            continue
        d = trend_direction(frames[tf]).to_frame("dir")
        a = align(base, d, tf, base_tf)[f"{tf}_dir"].fillna(0)
        total += w * a
        wsum += w
    return total / wsum if wsum else total


def confluence_for(side: Side, score: float) -> float:
    """Converte o score direcional em fator [0,1] para um lado específico."""
    return float(np.clip(0.5 + 0.5 * score * side.value, 0.0, 1.0))
