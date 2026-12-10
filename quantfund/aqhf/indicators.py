"""Indicadores técnicos estritamente causais.

Regra: o valor no índice `t` depende somente de dados com índice <= t. Pivôs (que precisam de
barras à direita para serem confirmados) são publicados apenas na barra de confirmação.
Todas as funções recebem/retornam `pd.Series`/`pd.DataFrame` alinhados ao índice de entrada.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def wilder(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean()


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    d = close.diff()
    up = wilder(d.clip(lower=0), n)
    dn = wilder((-d).clip(lower=0), n)
    rs = up / dn.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    out = out.where(dn != 0, 100.0)
    return out.where(up.notna())


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    line = ema(close, fast) - ema(close, slow)
    sig = line.ewm(span=signal, adjust=False, min_periods=signal).mean()
    return pd.DataFrame({"macd": line, "signal": sig, "hist": line - sig})


def bollinger(close: pd.Series, n: int = 20, k: float = 2.0) -> pd.DataFrame:
    mid = sma(close, n)
    sd = close.rolling(n, min_periods=n).std(ddof=0)
    upper, lower = mid + k * sd, mid - k * sd
    width = (upper - lower) / mid
    pct_b = (close - lower) / (upper - lower)
    return pd.DataFrame({"mid": mid, "upper": upper, "lower": lower, "width": width, "pct_b": pct_b})


def true_range(df: pd.DataFrame) -> pd.Series:
    prev = df["close"].shift(1)
    return pd.concat([df["high"] - df["low"], (df["high"] - prev).abs(), (df["low"] - prev).abs()], axis=1).max(axis=1)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    return wilder(true_range(df), n)


def adx(df: pd.DataFrame, n: int = 14) -> pd.DataFrame:
    up = df["high"].diff()
    dn = -df["low"].diff()
    plus_dm = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), index=df.index)
    minus_dm = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), index=df.index)
    tr = wilder(true_range(df), n)
    plus_di = 100 * wilder(plus_dm, n) / tr
    minus_di = 100 * wilder(minus_dm, n) / tr
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    return pd.DataFrame({"adx": wilder(dx, n), "plus_di": plus_di, "minus_di": minus_di})


def vwap(df: pd.DataFrame, session: str = "1D") -> pd.Series:
    """VWAP ancorado por sessão (UTC). Requer DatetimeIndex."""
    tp = (df["high"] + df["low"] + df["close"]) / 3
    key = df.index.floor(session)
    pv = (tp * df["volume"]).groupby(key).cumsum()
    vv = df["volume"].groupby(key).cumsum()
    return pv / vv.replace(0, np.nan)


def donchian(df: pd.DataFrame, n: int = 20) -> pd.DataFrame:
    """Canal das N barras ANTERIORES (exclui a barra atual) — permite testar rompimento em t."""
    return pd.DataFrame({
        "upper": df["high"].shift(1).rolling(n, min_periods=n).max(),
        "lower": df["low"].shift(1).rolling(n, min_periods=n).min(),
    })


def zscore(s: pd.Series, n: int = 20) -> pd.Series:
    m = s.rolling(n, min_periods=n).mean()
    sd = s.rolling(n, min_periods=n).std(ddof=0)
    return (s - m) / sd.replace(0, np.nan)


def relative_volume(volume: pd.Series, n: int = 20) -> pd.Series:
    """Volume atual / média das N barras anteriores."""
    return volume / volume.shift(1).rolling(n, min_periods=n).mean()


def realized_vol(close: pd.Series, n: int = 20, periods_per_year: float = 365 * 24 * 12) -> pd.Series:
    r = np.log(close).diff()
    return r.rolling(n, min_periods=n).std(ddof=0) * np.sqrt(periods_per_year)


def percentile_rank(s: pd.Series, n: int, min_periods: int | None = None) -> pd.Series:
    """Percentil (0..1) do valor atual dentro da janela das últimas N observações (inclui a atual)."""
    def _rank(w: np.ndarray) -> float:
        return float((w[:-1] < w[-1]).mean()) if len(w) > 1 else np.nan
    return s.rolling(n, min_periods=min_periods or n).apply(_rank, raw=True)


def efficiency_ratio(close: pd.Series, n: int = 20) -> pd.Series:
    """Kaufman ER: |variação líquida| / soma das variações absolutas. ~1 tendência, ~0 ruído."""
    net = (close - close.shift(n)).abs()
    path = close.diff().abs().rolling(n, min_periods=n).sum()
    return net / path.replace(0, np.nan)


def pivots(df: pd.DataFrame, left: int = 3, right: int = 3) -> pd.DataFrame:
    """Pivôs de alta/baixa publicados na barra de CONFIRMAÇÃO (t = pivô + right).

    Colunas: `pivot_high`/`pivot_low` = preço do pivô confirmado nesta barra (NaN caso contrário);
    `last_high`/`last_low` = último pivô confirmado conhecido até t (resistência/suporte).
    """
    w = left + right + 1
    hi_c = df["high"].rolling(w, min_periods=w).apply(lambda a: float(a[left] == a.max()), raw=True)
    lo_c = df["low"].rolling(w, min_periods=w).apply(lambda a: float(a[left] == a.min()), raw=True)
    ph = df["high"].shift(right).where(hi_c == 1.0)
    pl = df["low"].shift(right).where(lo_c == 1.0)
    return pd.DataFrame({"pivot_high": ph, "pivot_low": pl, "last_high": ph.ffill(), "last_low": pl.ffill()})


def divergence(price: pd.Series, osc: pd.Series, df_hl: pd.DataFrame, left: int = 3, right: int = 3) -> pd.DataFrame:
    """Divergências regulares entre preço e oscilador usando pivôs confirmados.

    bullish: novo pivô de baixa com preço menor que o anterior e oscilador maior.
    bearish: novo pivô de alta com preço maior que o anterior e oscilador menor.
    Publicado na barra de confirmação do segundo pivô.
    """
    pv = pivots(df_hl, left, right)
    osc_at_pivot = osc.shift(right)
    bull = pd.Series(False, index=price.index)
    bear = pd.Series(False, index=price.index)
    prev_low = prev_low_osc = prev_high = prev_high_osc = None
    pl, ph, oc = pv["pivot_low"].to_numpy(), pv["pivot_high"].to_numpy(), osc_at_pivot.to_numpy()
    for i in range(len(price)):
        if not np.isnan(pl[i]) and not np.isnan(oc[i]):
            if prev_low is not None and pl[i] < prev_low and oc[i] > prev_low_osc:
                bull.iat[i] = True
            prev_low, prev_low_osc = pl[i], oc[i]
        if not np.isnan(ph[i]) and not np.isnan(oc[i]):
            if prev_high is not None and ph[i] > prev_high and oc[i] < prev_high_osc:
                bear.iat[i] = True
            prev_high, prev_high_osc = ph[i], oc[i]
    return pd.DataFrame({"bullish": bull, "bearish": bear})


def rolling_corr(a: pd.Series, b: pd.Series, n: int = 100) -> pd.Series:
    ra, rb = np.log(a).diff(), np.log(b).diff()
    return ra.rolling(n, min_periods=n).corr(rb)


def rolling_beta(asset: pd.Series, bench: pd.Series, n: int = 100) -> pd.Series:
    ra, rb = np.log(asset).diff(), np.log(bench).diff()
    return ra.rolling(n, min_periods=n).cov(rb) / rb.rolling(n, min_periods=n).var()


def add_standard(df: pd.DataFrame) -> pd.DataFrame:
    """Anexa o conjunto padrão de features usado pelos motores. Não modifica a entrada."""
    out = df.copy()
    out["ema20"], out["ema50"], out["ema200"] = ema(df["close"], 20), ema(df["close"], 50), ema(df["close"], 200)
    out["rsi"] = rsi(df["close"], 14)
    out = out.join(macd(df["close"]).add_prefix("macd_"))
    out = out.join(bollinger(df["close"]).add_prefix("bb_"))
    out["atr"] = atr(df, 14)
    out = out.join(adx(df, 14))
    out["er"] = efficiency_ratio(df["close"], 20)
    out["rvol"] = relative_volume(df["volume"], 20)
    out["z"] = zscore(df["close"], 20)
    if isinstance(df.index, pd.DatetimeIndex):
        out["vwap"] = vwap(df)
    return out
