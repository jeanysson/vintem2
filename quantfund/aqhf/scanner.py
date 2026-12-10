"""Market Scanner — universo elegível e ranking de oportunidades.

Etapa 1 — Universo (dados de mercado agregados, barato): contratos PERPETUAL/USDT em TRADING,
listados há pelo menos `min_age_days`, com volume 24h mínimo, spread do book ticker abaixo do
limite e variação de preço não anormal.

Etapa 2 — Score de oportunidade (por ativo, combina):
    qualidade do sinal (Master) · liquidez · volatilidade útil · tendência/confluência MTF ·
    R:R líquido · condições de execução (spread) · custos (funding contra a posição)
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .exchange.filters import SymbolFilters


@dataclass(frozen=True)
class ScannerParams:
    min_quote_volume: float = 50_000_000.0     # USDT em 24h
    max_spread_bps: float = 5.0
    max_abs_change_24h: float = 0.35           # >35% em 24h → comportamento anormal
    min_age_days: int = 30
    max_universe: int = 40
    excluded: tuple[str, ...] = ()


@dataclass
class UniverseEntry:
    symbol: str
    quote_volume: float
    spread_bps: float
    change_24h: float
    range_24h: float
    liquidity_score: float = 0.0
    reasons_excluded: list[str] = field(default_factory=list)


def build_universe(tickers: list[dict], books: list[dict], filters: dict[str, SymbolFilters], now_ms: int,
                   p: ScannerParams = ScannerParams()) -> tuple[list[UniverseEntry], list[UniverseEntry]]:
    book = {b["symbol"]: b for b in books}
    eligible, excluded = [], []
    for t in tickers:
        sym = t["symbol"]
        f = filters.get(sym)
        e = UniverseEntry(sym, float(t.get("quoteVolume", 0)), math.inf, float(t.get("priceChangePercent", 0)) / 100, 0.0)
        hi, lo, last = float(t.get("highPrice", 0)), float(t.get("lowPrice", 0)), float(t.get("lastPrice", 0))
        e.range_24h = (hi - lo) / last if last > 0 else 0.0
        b = book.get(sym)
        if b:
            bid, ask = float(b["bidPrice"]), float(b["askPrice"])
            if bid > 0 and ask > 0:
                e.spread_bps = (ask - bid) / ((ask + bid) / 2) * 1e4
        if f is None or f.status != "TRADING" or f.contract_type != "PERPETUAL" or f.quote_asset != "USDT":
            e.reasons_excluded.append("não é perpétuo USDT em negociação")
        if sym in p.excluded:
            e.reasons_excluded.append("excluído manualmente")
        if f is not None and f.onboard_date_ms and (now_ms - f.onboard_date_ms) < p.min_age_days * 86_400_000:
            e.reasons_excluded.append("listado há pouco tempo")
        if e.quote_volume < p.min_quote_volume:
            e.reasons_excluded.append("volume insuficiente")
        if e.spread_bps > p.max_spread_bps:
            e.reasons_excluded.append(f"spread {e.spread_bps:.1f}bps")
        if abs(e.change_24h) > p.max_abs_change_24h:
            e.reasons_excluded.append("variação anormal 24h")
        (excluded if e.reasons_excluded else eligible).append(e)
    if eligible:
        lv = np.log10([max(x.quote_volume, 1) for x in eligible])
        lo_, hi_ = lv.min(), lv.max()
        for x, v in zip(eligible, lv):
            x.liquidity_score = float((v - lo_) / (hi_ - lo_)) if hi_ > lo_ else 1.0
    eligible.sort(key=lambda x: x.quote_volume, reverse=True)
    return eligible[: p.max_universe], excluded


@dataclass(frozen=True)
class OpportunityInputs:
    signal_score: float          # score do Master (0..1); 0 se não há sinal
    liquidity: float             # 0..1
    vol_quality: float           # 0..1 — volatilidade nem morta nem extrema
    mtf_alignment: float         # 0..1 — confluência para o lado do sinal
    net_rr: float                # R:R líquido de custos
    spread_bps: float
    funding_against_bps: float   # funding esperado contra a posição (bps por 8h)


def vol_quality(atr_pct: float, lo: float = 0.003, hi: float = 0.04) -> float:
    """1.0 dentro da faixa útil de ATR% (por barra de 15m/1h), decaindo fora dela."""
    if atr_pct <= 0:
        return 0.0
    if atr_pct < lo:
        return atr_pct / lo
    if atr_pct > hi:
        return max(0.0, 1 - (atr_pct - hi) / hi)
    return 1.0


def opportunity_score(x: OpportunityInputs, max_spread_bps: float = 5.0) -> float:
    if x.signal_score <= 0:
        return 0.0
    exec_q = max(0.0, 1 - x.spread_bps / max_spread_bps)
    rr_q = min(1.0, max(0.0, (x.net_rr - 1.0) / 2.0))
    cost_q = max(0.0, 1 - max(0.0, x.funding_against_bps) / 10.0)
    w = {"sig": 0.35, "liq": 0.15, "vol": 0.10, "mtf": 0.15, "rr": 0.10, "exec": 0.10, "cost": 0.05}
    s = (w["sig"] * x.signal_score + w["liq"] * x.liquidity + w["vol"] * x.vol_quality + w["mtf"] * x.mtf_alignment
         + w["rr"] * rr_q + w["exec"] * exec_q + w["cost"] * cost_q)
    return float(round(100 * s, 2))
