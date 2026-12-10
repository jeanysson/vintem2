"""Download e cache de histórico oficial da Binance (klines e funding).

Valida integridade: índice monotônico, sem duplicatas, gaps reportados, OHLC consistente.
Dados com problemas não são "consertados" silenciosamente — o relatório de integridade é devolvido.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

import pandas as pd

from ..exchange.binance import BinanceFutures
from ..mtf import TF

CACHE = Path("data_cache")


def integrity_report(df: pd.DataFrame, tf: str) -> dict:
    step = pd.Timedelta(TF[tf])
    diffs = df.index.to_series().diff().dropna()
    bad_ohlc = ((df["high"] < df[["open", "close"]].max(axis=1)) | (df["low"] > df[["open", "close"]].min(axis=1)) | (df[["open", "high", "low", "close"]] <= 0).any(axis=1))
    return {
        "rows": int(len(df)),
        "monotonic": bool(df.index.is_monotonic_increasing),
        "duplicates": int(df.index.duplicated().sum()),
        "gaps": int((diffs > step).sum()),
        "max_gap": str(diffs.max()) if len(diffs) else "0",
        "bad_ohlc": int(bad_ohlc.sum()),
    }


async def download_klines(client: BinanceFutures, symbol: str, tf: str, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    parts, cur = [], int(start.timestamp() * 1000)
    end_ms = int(end.timestamp() * 1000)
    step_ms = int(pd.Timedelta(TF[tf]).total_seconds() * 1000)
    while cur < end_ms:
        df = await client.klines(symbol, tf, start_ms=cur, end_ms=end_ms, limit=1500)
        if df.empty:
            break
        parts.append(df)
        cur = int(df.index[-1].timestamp() * 1000) + step_ms
        await asyncio.sleep(0.1)
    if not parts:
        return pd.DataFrame()
    out = pd.concat(parts)
    out = out[~out.index.duplicated()].sort_index()
    # descarta o candle ainda aberto
    now = pd.Timestamp.now(tz="UTC")
    return out[out.index + pd.Timedelta(TF[tf]) <= now]


async def download_funding(client: BinanceFutures, symbol: str, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
    parts, cur, end_ms = [], int(start.timestamp() * 1000), int(end.timestamp() * 1000)
    while cur < end_ms:
        s = await client.funding_history(symbol, start_ms=cur, end_ms=end_ms, limit=1000)
        if s.empty:
            break
        parts.append(s)
        cur = int(s.index[-1].timestamp() * 1000) + 1
        await asyncio.sleep(0.1)
    return pd.concat(parts).sort_index() if parts else pd.Series(dtype=float)


def cache_path(symbol: str, tf: str, kind: str = "klines") -> Path:
    return CACHE / f"{symbol}_{tf}_{kind}.csv.gz"


def save(df: pd.DataFrame | pd.Series, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, compression="gzip")


def load_klines(symbol: str, tf: str) -> pd.DataFrame:
    df = pd.read_csv(cache_path(symbol, tf), index_col=0, parse_dates=True, compression="gzip")
    df.index = pd.to_datetime(df.index, utc=True)
    return df


def load_funding(symbol: str) -> pd.Series | None:
    p = cache_path(symbol, "8h", "funding")
    if not p.exists():
        return None
    s = pd.read_csv(p, index_col=0, parse_dates=True, compression="gzip").iloc[:, 0]
    s.index = pd.to_datetime(s.index, utc=True)
    return s
