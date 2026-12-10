"""Baixa klines 15m + funding de data.binance.vision para data_cache/. Uso: python scripts/download_vision.py BTCUSDT,ETHUSDT"""
import sys, httpx
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))
from aqhf.data import vision, loader
syms = sys.argv[1].split(",")
with httpx.Client(timeout=60) as c:
    for s in syms:
        k = vision.klines(s, "15m", "2023-01", "2026-11", c)
        f = vision.funding(s, "2023-01", "2026-11", c)
        loader.save(k, loader.cache_path(s, "15m")); loader.save(f, loader.cache_path(s, "8h", "funding"))
        print(s, k.index[0], k.index[-1], loader.integrity_report(k, "15m"), "funding", len(f), flush=True)
