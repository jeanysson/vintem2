"""Estudo de eventos: regras de SHORT em pumps extremos ("qualquer token").

Para cada contrato USDT-M (inclusive deslistados) baixa klines de 5m e funding de
data.binance.vision e detecta os disparos das regras com simulação INTRABAR ("tempo real"):

- IFR(14) cruza para cima de T: preço exato p* em que o RSI de Wilder atinge T dentro do candle,
  a partir das médias do candle anterior:  p* = c_prev + 13·(RS·avgDn − avgUp),  RS = T/(100−T).
  Exige RSI do candle anterior < T (cruzamento).
- Intervalo do candle ≥ X%: (preço − mínima até agora)/mínima, com a mínima acumulada pelos
  sub-candles de 5m do candle da regra. Dentro de um sub-candle assume-se mínima antes da máxima
  (suposição otimista para o disparo, declarada no relatório).
- Distância da MME9 ≥ D: com a EMA atualizada pelo preço vivo, p ≥ e_prev·(1 + D/(1−α−Dα)).
Entrada = max(preço exigido, abertura do sub-candle), desde que ≤ máxima do sub-candle.

Saída: um .npz por símbolo com os eventos e o caminho de 5m dos 7 dias seguintes.
Uso: python scripts/pump_short_events.py universe.txt out_dir 2025-10 2026-11
"""
from __future__ import annotations

import io
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from aqhf.data.vision import BASE, KLINE_COLS, months  # noqa: E402

RULES = [
    # nome, timeframe, rsi_threshold, range_min, ema9_dist
    ("short_media", "15min", None, 0.30, 0.40),
    ("ifr5", "5min", 98.0, 0.05, None),
    ("ifr4h", "4h", 97.0, None, None),
    ("diario", "1D", 98.0, None, None),
    ("short_ifr", "15min", 97.0, 0.05, None),
]
HORIZON = 7 * 288   # 7 dias de barras de 5m


def fetch(client: httpx.Client, url: str) -> bytes | None:
    for _ in range(3):
        try:
            r = client.get(url)
            if r.status_code == 404:
                return None
            r.raise_for_status()
            return r.content
        except httpx.HTTPError:
            continue
    return None


def read_zip_csv(blob: bytes, names: list[str]) -> pd.DataFrame:
    z = zipfile.ZipFile(io.BytesIO(blob))
    raw = z.read(z.namelist()[0]).decode()
    hdr = not raw[:1].isdigit()
    df = pd.read_csv(io.StringIO(raw), header=0 if hdr else None, names=None if hdr else names)
    df.columns = names[: len(df.columns)]
    return df


def load_symbol(client: httpx.Client, sym: str, m0: str, m1: str) -> tuple[pd.DataFrame, pd.Series]:
    ks, fs = [], []
    for m in months(m0, m1):
        b = fetch(client, f"{BASE}/klines/{sym}/5m/{sym}-5m-{m}.zip")
        if b:
            ks.append(read_zip_csv(b, KLINE_COLS))
        b = fetch(client, f"{BASE}/fundingRate/{sym}/{sym}-fundingRate-{m}.zip")
        if b:
            fs.append(read_zip_csv(b, ["calc_time", "funding_interval_hours", "last_funding_rate"]))
    if not ks:
        return pd.DataFrame(), pd.Series(dtype=float)
    k = pd.concat(ks, ignore_index=True)
    k.index = pd.to_datetime(k["open_time"].astype("int64"), unit="ms", utc=True)
    k = k[["open", "high", "low", "close", "quote_volume"]].astype(float)
    k = k[~k.index.duplicated()].sort_index()
    # candles sem negociação (contrato parado/deslistado: o arquivo repete o último preço) são descartados;
    # a série termina no último negócio real
    k = k[k["quote_volume"] > 0]
    k.index = k.index.as_unit("ns")
    if fs:
        f = pd.concat(fs, ignore_index=True)
        fi = pd.DatetimeIndex(pd.to_datetime(f["calc_time"].astype("int64"), unit="ms", utc=True)).as_unit("ns")
        fser = pd.Series(f["last_funding_rate"].astype(float).to_numpy(), index=fi).sort_index()
    else:
        fser = pd.Series(dtype=float)
    return k, fser


def wilder_state(close: pd.Series, n: int = 14) -> tuple[pd.Series, pd.Series, pd.Series]:
    d = close.diff()
    au = d.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    ad = (-d).clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rsi = 100 - 100 / (1 + au / ad.replace(0, np.nan))
    rsi = rsi.where(ad != 0, 100.0)
    return au, ad, rsi


def detect(k: pd.DataFrame, rule: tuple, start: pd.Timestamp) -> pd.DataFrame:
    name, tf, T, rmin, dist = rule
    agg = k.resample(tf, label="left", closed="left").agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    # requisito de preço por candle (a partir do estado do candle ANTERIOR, já fechado)
    req = pd.Series(0.0, index=agg.index)
    if T is not None:
        au, ad, rsi = wilder_state(agg["close"])
        rs = T / (100 - T)
        p_rsi = agg["close"] + 13 * (rs * ad - au)                         # p* calculado no candle t-1
        ok_cross = rsi < T
        p_rsi = p_rsi.where(ok_cross).shift(1)                             # aplica ao candle t
        req = np.maximum(req, p_rsi)
    if dist is not None:
        a = 0.2
        e = agg["close"].ewm(span=9, adjust=False, min_periods=9).mean()
        p_ema = (e * (1 + dist / (1 - a - dist * a))).shift(1)
        req = np.maximum(req, p_ema)
    # projeta nos sub-candles de 5m
    cid = k.index.floor(tf) if tf != "1D" else k.index.normalize()
    sub = k.copy()
    sub["cid"] = cid
    sub["req_c"] = req.reindex(cid).to_numpy()
    sub["cumlow"] = sub.groupby("cid")["low"].cummin()
    need = sub["req_c"].copy()
    if rmin is not None:
        need = np.maximum(need, sub["cumlow"] * (1 + rmin))
    need = need.where(sub["req_c"].notna())
    entry = np.maximum(need, sub["open"])
    hit = (sub["high"] >= need) & need.notna() & (sub.index >= start)
    ev = sub.loc[hit, ["cid"]].assign(entry=entry[hit])
    ev.index = ev.index.as_unit("ns")
    ev = ev[~ev["cid"].duplicated()]          # no máximo um disparo por candle da regra
    ev["rule"] = name
    return ev


def process(sym: str, out: Path, m0: str, m1: str, start: pd.Timestamp) -> str:
    dst = out / f"{sym}.npz"
    if dst.exists():
        return f"{sym}: cache"
    with httpx.Client(timeout=60) as c:
        k, fser = load_symbol(c, sym, m0, m1)
    if k.empty or len(k) < 300:
        np.savez_compressed(dst, n=0)
        return f"{sym}: sem dados"
    evs = pd.concat([detect(k, r, start) for r in RULES])
    if evs.empty or not isinstance(evs.index, pd.DatetimeIndex):
        np.savez_compressed(dst, n=0)
        return f"{sym}: 0 eventos"
    pos = k.index.get_indexer(evs.index)
    H, L, C = (k[c].to_numpy(np.float32) for c in ("high", "low", "close"))
    paths = np.full((len(evs), 3, HORIZON), np.nan, dtype=np.float32)
    for j, p in enumerate(pos):
        seg = slice(p, min(p + HORIZON, len(k)))
        n = seg.stop - seg.start
        paths[j, 0, :n], paths[j, 1, :n], paths[j, 2, :n] = H[seg], L[seg], C[seg]
    qv24 = k["quote_volume"].rolling(288, min_periods=1).sum().shift(1).to_numpy()
    np.savez_compressed(
        dst, n=len(evs), ts=evs.index.asi8, rule=evs["rule"].to_numpy(str), entry=evs["entry"].to_numpy(float),
        paths=paths, start_ts=k.index.asi8[pos] if len(pos) else np.array([], dtype=np.int64),
        qv24=qv24[pos] if len(pos) else np.array([]),
        last_ts=k.index.asi8[-1], f_ts=fser.index.asi8, f_rate=fser.to_numpy(float))
    return f"{sym}: {len(evs)} eventos"


def main() -> None:
    uni, out, m0, m1 = Path(sys.argv[1]).read_text().split(), Path(sys.argv[2]), sys.argv[3], sys.argv[4]
    start = pd.Timestamp(sys.argv[5] if len(sys.argv) > 5 else "2025-12-01", tz="UTC")
    out.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(8) as ex:
        for i, msg in enumerate(ex.map(lambda s: process(s, out, m0, m1, start), uni)):
            if i % 50 == 0 or "eventos" in msg and int(msg.split(": ")[1].split()[0]) > 50:
                print(i, msg, flush=True)
    print("FIM", flush=True)


if __name__ == "__main__":
    main()
