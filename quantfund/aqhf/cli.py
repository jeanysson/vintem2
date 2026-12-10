"""Linha de comando.

  aqhf download --symbols BTCUSDT,ETHUSDT --tf 15m --days 365
  aqhf backtest --symbols BTCUSDT,ETHUSDT --tf 15m [--standalone trend_momentum]
  aqhf walkforward --symbols BTCUSDT --strategy trend_momentum --train 120 --test 30

Os comandos de backtest leem SOMENTE dados reais previamente baixados (data_cache/).
Nenhum resultado é inventado: se não houver dados, o comando falha.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys

import pandas as pd

from .backtest.engine import Backtester, BacktestConfig
from .config import RiskLimits
from .data import loader
from .research import metrics, validation
from .strategies import REGISTRY, default_strategies


def _load(symbols: list[str], tf: str):
    data, funding = {}, {}
    for s in symbols:
        try:
            data[s] = loader.load_klines(s, tf)
        except FileNotFoundError:
            sys.exit(f"sem dados para {s} {tf}: rode `aqhf download` primeiro")
        f = loader.load_funding(s)
        if f is not None:
            funding[s] = f
        print(f"{s}: integridade {loader.integrity_report(data[s], tf)}")
    return data, funding


async def _download(symbols: list[str], tf: str, days: int, testnet: bool) -> None:
    from .exchange.binance import BinanceFutures
    c = BinanceFutures(testnet=testnet)
    end = pd.Timestamp.now(tz="UTC").floor("min")
    start = end - pd.Timedelta(days=days)
    try:
        for s in symbols:
            df = await loader.download_klines(c, s, tf, start, end)
            loader.save(df, loader.cache_path(s, tf))
            fr = await loader.download_funding(c, s, start, end)
            loader.save(fr, loader.cache_path(s, "8h", "funding"))
            print(s, loader.integrity_report(df, tf), f"funding={len(fr)}")
    finally:
        await c.close()


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser("aqhf")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("download"); d.add_argument("--symbols", required=True); d.add_argument("--tf", default="15m")
    d.add_argument("--days", type=int, default=365); d.add_argument("--testnet", action="store_true")
    b = sub.add_parser("backtest"); b.add_argument("--symbols", required=True); b.add_argument("--tf", default="15m")
    b.add_argument("--standalone"); b.add_argument("--equity", type=float, default=10_000)
    b.add_argument("--trades-csv")
    w = sub.add_parser("walkforward"); w.add_argument("--symbols", required=True); w.add_argument("--tf", default="15m")
    w.add_argument("--strategy", required=True); w.add_argument("--train", type=int, default=120); w.add_argument("--test", type=int, default=30)
    a = ap.parse_args(argv)
    syms = [s.strip().upper() for s in a.symbols.split(",")]

    if a.cmd == "download":
        asyncio.run(_download(syms, a.tf, a.days, a.testnet))
        return
    data, funding = _load(syms, a.tf)
    if a.cmd == "backtest":
        strats = [REGISTRY[a.standalone](base_tf=a.tf)] if a.standalone else default_strategies(a.tf)
        cfg = BacktestConfig(initial_equity=a.equity, base_tf=a.tf, use_master=not a.standalone)
        res = Backtester(data, strats, RiskLimits(), config=cfg, funding=funding).run()
        m = metrics.summarize(res.trades, res.equity)
        print(json.dumps(m, indent=2, default=str))
        print("eventos de risco:", len(res.risk_events))
        if a.trades_csv:
            res.trades.to_csv(a.trades_csv, index=False)
    elif a.cmd == "walkforward":
        st = REGISTRY[a.strategy](base_tf=a.tf)
        grids = {
            "trend_momentum": {"adx_min": [18.0, 22.0, 26.0], "stop_atr": [1.5, 2.0, 2.5]},
            "mean_reversion": {"z_entry": [2.0, 2.2, 2.5], "stop_atr": [1.0, 1.5, 2.0]},
            "vol_breakout": {"rvol_min": [1.5, 1.8, 2.2], "stop_atr": [1.0, 1.5, 2.0]},
        }
        wf = validation.walk_forward(data, st, grids[a.strategy], a.train, a.test,
                                     base_cfg=BacktestConfig(base_tf=a.tf, use_master=False, learn=False))
        dr = wf.oos_equity.resample("1D").last().pct_change().dropna()
        dsr = validation.deflated_sharpe(dr, wf.total_trials)
        mc = validation.monte_carlo_drawdown(wf.oos_trades["net_pnl"].to_numpy(), 10_000)
        print(json.dumps({"oos": wf.oos_metrics, "deflated_sharpe": dsr, "monte_carlo": mc,
                          "folds": [{"test": [str(f.test[0]), str(f.test[1])], "params": f.best_params,
                                     "test_net_return": f.test_metrics["net_return"], "test_trades": f.test_metrics["trades"]} for f in wf.folds]},
                         indent=2, default=str))


if __name__ == "__main__":
    main()
