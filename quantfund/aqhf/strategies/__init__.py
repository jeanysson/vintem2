from .base import Strategy, StrategyParams
from .breakout import BreakoutParams, VolatilityBreakout
from .mean_reversion import MeanReversion, MeanRevParams
from .trend import TrendFollowing, TrendParams

REGISTRY: dict[str, type[Strategy]] = {
    TrendFollowing.name: TrendFollowing,
    MeanReversion.name: MeanReversion,
    VolatilityBreakout.name: VolatilityBreakout,
}


def default_strategies(base_tf: str = "15m") -> list[Strategy]:
    return [TrendFollowing(base_tf=base_tf), MeanReversion(base_tf=base_tf), VolatilityBreakout(base_tf=base_tf)]
