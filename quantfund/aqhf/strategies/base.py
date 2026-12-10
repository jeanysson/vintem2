"""Interface comum dos motores de estratégia.

Ciclo: `prepare(base)` calcula (vetorizado, causal) todas as features necessárias uma única vez;
`signal_at(feat, i, symbol)` lê APENAS a linha i (e anteriores) e devolve um `Signal` ou None.
O mesmo par de métodos é usado em backtest e em tempo real (onde `i` é sempre a última linha).
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, replace
from typing import Any, ClassVar

import numpy as np
import pandas as pd

from .. import mtf
from ..core.types import Signal


@dataclass(frozen=True)
class StrategyParams:
    pass


class Strategy(ABC):
    name: ClassVar[str]
    family: ClassVar[str]
    context_tfs: ClassVar[tuple[str, ...]] = ("1h", "4h")
    Params: ClassVar[type[StrategyParams]] = StrategyParams

    def __init__(self, params: StrategyParams | None = None, base_tf: str = "15m") -> None:
        self.params = params or self.Params()
        self.base_tf = base_tf

    @property
    def id(self) -> str:
        return f"{self.name}@{self.base_tf}"

    def with_params(self, **kw: Any) -> "Strategy":
        return type(self)(replace(self.params, **kw), self.base_tf)

    def describe(self) -> dict[str, Any]:
        return {"name": self.name, "family": self.family, "base_tf": self.base_tf,
                "context_tfs": list(self.context_tfs), "params": asdict(self.params)}

    def prepare(self, base: pd.DataFrame) -> pd.DataFrame:
        frames = mtf.build_frames(base, tuple(tf for tf in self.context_tfs if tf != self.base_tf), self.base_tf)
        feat = frames[self.base_tf]
        for tf in self.context_tfs:
            if tf == self.base_tf:
                continue
            f = frames[tf]
            ctx = pd.DataFrame({"dir": mtf.trend_direction(f), "adx": f["adx"], "atr": f["atr"],
                                "bb_width": f["bb_width"], "rsi": f["rsi"]}, index=f.index)
            feat = feat.join(mtf.align(base, ctx, tf, self.base_tf))
        weights = {tf: w for tf, w in mtf.DEFAULT_WEIGHTS.items() if tf in self.context_tfs}
        if weights:
            score = pd.Series(0.0, index=feat.index)
            for tf, w in weights.items():
                score += w * feat[f"{tf}_dir"].fillna(0)
            feat["mtf_score"] = score / sum(weights.values())
        else:
            feat["mtf_score"] = 0.0
        return self._extra(feat)

    def _extra(self, feat: pd.DataFrame) -> pd.DataFrame:
        return feat

    @abstractmethod
    def signal_at(self, feat: pd.DataFrame, i: int, symbol: str) -> Signal | None: ...

    @staticmethod
    def row(feat: pd.DataFrame, i: int):
        """Linha i como mapeamento. O backtester pré-materializa registros em feat.attrs para velocidade."""
        recs = feat.attrs.get("_records")
        return recs[i] if recs is not None else feat.iloc[i]

    @staticmethod
    def _ok(*vals: float) -> bool:
        return all(v is not None and np.isfinite(v) for v in vals)
