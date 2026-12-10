"""Histórico oficial da Binance via data.binance.vision (arquivos mensais públicos).

Alternativa à REST API quando ela não está acessível (ex.: servidor em região restrita) e mais
adequada para histórico longo. Cada arquivo é verificado pelo SHA-256 publicado (.CHECKSUM).
Contém também contratos deslistados — útil para mitigar survivorship bias.
"""
from __future__ import annotations

import hashlib
import io
import zipfile

import httpx
import pandas as pd

BASE = "https://data.binance.vision/data/futures/um/monthly"


class ChecksumError(Exception):
    pass


def _get_verified(client: httpx.Client, url: str) -> bytes | None:
    r = client.get(url)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    c = client.get(url + ".CHECKSUM")
    if c.status_code == 200:
        expected = c.text.split()[0].strip().lower()
        got = hashlib.sha256(r.content).hexdigest()
        if got != expected:
            raise ChecksumError(f"{url}: sha256 {got} != {expected}")
    return r.content


def _read_csv(blob: bytes, names: list[str]) -> pd.DataFrame:
    z = zipfile.ZipFile(io.BytesIO(blob))
    raw = z.read(z.namelist()[0]).decode()
    has_header = not raw[:1].isdigit()
    return pd.read_csv(io.StringIO(raw), header=0 if has_header else None, names=None if has_header else names)


KLINE_COLS = ["open_time", "open", "high", "low", "close", "volume", "close_time", "quote_volume", "count",
              "taker_buy_volume", "taker_buy_quote_volume", "ignore"]


def months(start: str, end: str) -> list[str]:
    return [p.strftime("%Y-%m") for p in pd.period_range(start, end, freq="M")]


def klines(symbol: str, tf: str, start: str, end: str, client: httpx.Client | None = None) -> pd.DataFrame:
    own = client is None
    client = client or httpx.Client(timeout=60)
    parts = []
    try:
        for m in months(start, end):
            blob = _get_verified(client, f"{BASE}/klines/{symbol}/{tf}/{symbol}-{tf}-{m}.zip")
            if blob is None:
                continue
            df = _read_csv(blob, KLINE_COLS)
            df.columns = KLINE_COLS[: len(df.columns)]
            parts.append(df)
    finally:
        if own:
            client.close()
    if not parts:
        return pd.DataFrame()
    df = pd.concat(parts, ignore_index=True)
    df.index = pd.to_datetime(df["open_time"].astype("int64"), unit="ms", utc=True)
    df.index.name = "time"
    df = df.rename(columns={"taker_buy_volume": "taker_buy_volume"})
    out = df[["open", "high", "low", "close", "volume", "quote_volume", "taker_buy_volume"]].astype(float)
    return out[~out.index.duplicated()].sort_index()


def funding(symbol: str, start: str, end: str, client: httpx.Client | None = None) -> pd.Series:
    own = client is None
    client = client or httpx.Client(timeout=60)
    parts = []
    try:
        for m in months(start, end):
            blob = _get_verified(client, f"{BASE}/fundingRate/{symbol}/{symbol}-fundingRate-{m}.zip")
            if blob is None:
                continue
            parts.append(_read_csv(blob, ["calc_time", "funding_interval_hours", "last_funding_rate"]))
    finally:
        if own:
            client.close()
    if not parts:
        return pd.Series(dtype=float)
    df = pd.concat(parts, ignore_index=True)
    idx = pd.to_datetime(df["calc_time"].astype("int64"), unit="ms", utc=True).dt.floor("min")
    s = pd.Series(df["last_funding_rate"].astype(float).to_numpy(), index=idx, name="funding_rate")
    return s[~s.index.duplicated()].sort_index()
