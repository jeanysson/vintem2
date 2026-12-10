"""Uso: TF=1h python scripts/segmented_backtest.py BTCUSDT,ETHUSDT fund|trend_momentum|mean_reversion|vol_breakout out_prefix [real|zero]"""
"""Backtest segmentado por trimestre: cada segmento é independente (US$10k, aquecimento de 20 dias)."""
import sys, json, time
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))
import pandas as pd
from aqhf.data import loader
from aqhf.backtest.engine import Backtester, BacktestConfig
from aqhf.strategies import default_strategies, REGISTRY
from aqhf.research.metrics import summarize, profit_factor
syms = sys.argv[1].split(","); mode = sys.argv[2]; out = sys.argv[3]
from aqhf.config import CostModel
costs = CostModel(maker_fee=0, taker_fee=0, slippage_bps=0, slippage_atr_frac=0, apply_funding=False) if len(sys.argv) > 4 and sys.argv[4] == "zero" else CostModel()
import os
from aqhf import mtf
TFB = os.environ.get("TF", "15m"); RTF = "4h" if TFB == "1h" else "1h"
data = {s: loader.load_klines(s, "15m") for s in syms}
if TFB != "15m":
    data = {s: mtf.resample(d, TFB, "15m") for s, d in data.items()}
fund = {s: loader.load_funding(s) for s in syms}
start = max(d.index[0] for d in data.values()) + pd.Timedelta(days=45)
end = min(d.index[-1] for d in data.values())
qs = pd.date_range(start.normalize(), end, freq="QS")
bounds = [start] + [q for q in qs if q > start] + [end]
rows, trades = [], []
t0 = time.time()
for a, b in zip(bounds[:-1], bounds[1:]):
    sl = {s: d[(d.index >= a - pd.Timedelta(days=45)) & (d.index < b)] for s, d in data.items()}
    if mode == "fund":
        strats, cfg = default_strategies(TFB), BacktestConfig(use_master=True, trade_start=a, warmup_bars=0, base_tf=TFB, regime_tf=RTF)
    else:
        strats, cfg = [REGISTRY[mode](base_tf=TFB)], BacktestConfig(use_master=False, learn=False, trade_start=a, warmup_bars=0, base_tf=TFB, regime_tf=RTF)
    r = Backtester(sl, strats, costs=costs, config=cfg, funding=fund).run()
    eq = r.equity[r.equity.index >= a]
    m = summarize(r.trades, eq)
    halted = any(e["breaker"] == "drawdown" and e["event"] == "TRIP" for e in r.risk_events)
    rows.append({"inicio": a.date(), "fim": b.date(), "trades": m["trades"], "retorno_liq": m["net_return"],
                 "pf": m["profit_factor"], "win": m["win_rate"], "mdd": m["max_drawdown"],
                 "bruto": m["gross_pnl"], "taxas": m["fees"], "funding": m["funding"], "dd_breaker": halted})
    trades.append(r.trades.assign(segmento=str(a.date())))
seg = pd.DataFrame(rows)
T = pd.concat(trades, ignore_index=True)
seg.to_csv(out + "_segments.csv", index=False); T.to_csv(out + "_trades.csv", index=False)
agg = {"segmentos": len(seg), "segmentos_positivos": int((seg.retorno_liq > 0).sum()),
       "retorno_medio_trimestre": float(seg.retorno_liq.mean()), "retorno_composto": float((1 + seg.retorno_liq).prod() - 1),
       "trades": int(len(T)), "pf": profit_factor(T.net_pnl) if len(T) else 0, "win_rate": float((T.net_pnl > 0).mean()) if len(T) else 0,
       "expectancy_r": float(T.r_multiple.mean()) if len(T) else 0,
       "bruto": float(T.gross_pnl.sum()), "taxas": float(T.fees.sum()), "funding": float(T.funding.sum()), "liquido": float(T.net_pnl.sum()),
       "pior_mdd_trimestre": float(seg.mdd.max()), "trimestres_com_dd_breaker": int(seg.dd_breaker.sum()), "secs": round(time.time() - t0)}
json.dump(agg, open(out + "_agg.json", "w"), indent=1)
print(json.dumps(agg))
