"""Geradores de dados SINTÉTICOS para testes de software.

Estes dados existem apenas para verificar a correção do código (causalidade, contabilidade,
limites de risco). Eles NÃO são usados para avaliar rentabilidade de estratégias.
"""
import numpy as np
import pandas as pd
import pytest


def synthetic_ohlcv(n: int = 6000, seed: int = 1, start: str = "2024-01-01", freq: str = "15min",
                    price: float = 100.0, regimes: bool = True) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    drift = np.zeros(n)
    vol = np.full(n, 0.004)
    if regimes:
        seg = n // 6
        drift[0:seg] = 0.0006; drift[seg:2 * seg] = 0.0; drift[2 * seg:3 * seg] = -0.0006
        vol[3 * seg:4 * seg] = 0.002; vol[4 * seg:5 * seg] = 0.009; drift[5 * seg:] = 0.0003
    r = drift + vol * rng.standard_normal(n)
    close = price * np.exp(np.cumsum(r))
    open_ = np.concatenate([[price], close[:-1]])
    spread = np.abs(rng.standard_normal(n)) * vol * close
    high = np.maximum(open_, close) + spread
    low = np.minimum(open_, close) - spread
    volume = rng.lognormal(10, 0.5, n) * (1 + 3 * (np.abs(r) > 2.5 * vol))
    idx = pd.date_range(start, periods=n, freq=freq, tz="UTC")
    return pd.DataFrame({"open": open_, "high": high, "low": low, "close": close, "volume": volume}, index=idx)


@pytest.fixture
def ohlcv():
    return synthetic_ohlcv()
