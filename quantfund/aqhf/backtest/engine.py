"""Backtester de carteira, orientado a eventos, barra a barra.

Garantias metodológicas:
- Sinais calculados no FECHAMENTO da barra t; entradas executadas na ABERTURA de t+1 com
  slippage e taxa taker. Se a abertura já ultrapassou o stop, a entrada é cancelada.
- Stops verificados antes dos alvos na mesma barra (convenção pessimista).
- Funding aplicado a cada 8h (00/08/16 UTC) sobre o notional, ou com a série real fornecida.
- Resultado reportado sempre LÍQUIDO (taxas + slippage + funding).
- Usa exatamente os mesmos objetos Strategy / AIMaster / RiskEngine da operação real.

Modos:
- `use_master=True`: comitê completo (Master + Risk) — simula o fundo.
- `use_master=False`: cada sinal válido com R:R líquido mínimo é levado ao Risk — usado pelo
  Research Lab para avaliar uma estratégia isoladamente.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

import numpy as np
import pandas as pd

from .. import mtf
from ..config import CostModel, RiskLimits
from ..core.types import Decision, Regime
from ..exchange.filters import SymbolFilters, generic_filters
from ..execution.position_manager import ManagedPosition
from ..master import AIMaster, MasterParams
from ..regime import classify
from ..risk.engine import AccountState, OpenRisk, RiskEngine
from ..strategies.base import Strategy, column_arrays

FUNDING_HOURS = (0, 8, 16)


@dataclass
class BacktestConfig:
    initial_equity: float = 10_000.0
    base_tf: str = "15m"
    regime_tf: str = "1h"
    use_master: bool = True
    learn: bool = True                 # Master aprende com trades fechados (apenas passado)
    entry_fractions: tuple[float, ...] = (0.6, 0.4)
    default_funding_rate: float = 0.0001
    corr_window: int = 200
    warmup_bars: int = 300
    trade_start: pd.Timestamp | None = None   # nenhuma entrada antes disto (aquecimento de indicadores)
    trade_end: pd.Timestamp | None = None     # nenhuma entrada depois disto


@dataclass
class BacktestResult:
    trades: pd.DataFrame
    equity: pd.Series
    decisions: list[Decision]
    risk_events: list[dict]
    config: BacktestConfig
    tracker_snapshot: dict = field(default_factory=dict)

    @property
    def net_return(self) -> float:
        return float(self.equity.iloc[-1] / self.equity.iloc[0] - 1) if len(self.equity) else 0.0


class Backtester:
    def __init__(self, data: dict[str, pd.DataFrame], strategies: list[Strategy],
                 limits: RiskLimits = RiskLimits(), costs: CostModel = CostModel(),
                 config: BacktestConfig = BacktestConfig(), master: AIMaster | None = None,
                 funding: dict[str, pd.Series] | None = None,
                 filters: dict[str, SymbolFilters] | None = None) -> None:
        self.data = {s: d.sort_index() for s, d in data.items()}
        self.strategies = strategies
        self.costs = costs
        self.cfg = config
        self.risk = RiskEngine(limits, costs)
        self.master = master or AIMaster(MasterParams(min_net_rr=limits.min_reward_risk, max_spread_bps=limits.max_spread_bps), costs)
        self.funding = funding or {}
        self.filters = filters or {}

    # ------------------------------------------------------------------ preparação
    def _prepare(self) -> None:
        self.feats: dict[str, dict[str, pd.DataFrame]] = {}
        self.cols: dict[str, dict[str, dict]] = {}
        self.regimes: dict[str, np.ndarray] = {}
        self.mtf_score: dict[str, np.ndarray] = {}
        self.arr: dict[str, dict[str, np.ndarray]] = {}
        self.pos_of: dict[str, dict[pd.Timestamp, int]] = {}
        for sym, df in self.data.items():
            self.feats[sym], self.cols[sym] = {}, {}
            for st in self.strategies:
                f = st.prepare(df)
                self.feats[sym][st.id] = f
                self.cols[sym][st.id] = column_arrays(f)
            higher = mtf.resample(df, self.cfg.regime_tf, self.cfg.base_tf)
            reg = classify(higher)[["regime"]]
            self.regimes[sym] = mtf.align(df, reg, self.cfg.regime_tf, self.cfg.base_tf)["%s_regime" % self.cfg.regime_tf].fillna(Regime.UNKNOWN.value).to_numpy()
            anyf = next(iter(self.feats[sym].values()))
            self.mtf_score[sym] = anyf["mtf_score"].fillna(0).to_numpy()
            self.arr[sym] = {c: df[c].to_numpy(dtype=float) for c in ("open", "high", "low", "close")}
            self.arr[sym]["atr"] = anyf["atr"].to_numpy(dtype=float)
            self.pos_of[sym] = {t: i for i, t in enumerate(df.index)}
            if sym not in self.filters:
                self.filters[sym] = generic_filters(sym, float(df["close"].iloc[0]))

    def _funding_rate(self, sym: str, ts: pd.Timestamp) -> float | None:
        """Série real: aplica exatamente nos horários de cobrança registrados (8h ou 4h).
        Sem série: taxa padrão às 00/08/16 UTC."""
        ser = self.funding.get(sym)
        if ser is not None:
            v = ser.get(ts)
            return float(v) if v is not None and np.isfinite(v) else None
        if ts.minute != 0 or ts.hour not in FUNDING_HOURS:
            return None
        return self.cfg.default_funding_rate

    def _corr(self, a: str, b: str, ts: pd.Timestamp) -> float:
        ia, ib = self.pos_of[a].get(ts), self.pos_of[b].get(ts)
        if ia is None or ib is None:
            return 0.0
        n = self.cfg.corr_window
        if ia < n or ib < n:
            return 0.0
        ra = np.diff(np.log(self.arr[a]["close"][ia - n:ia + 1]))
        rb = np.diff(np.log(self.arr[b]["close"][ib - n:ib + 1]))
        if ra.std() == 0 or rb.std() == 0:
            return 0.0
        return float(np.corrcoef(ra, rb)[0, 1])

    # ------------------------------------------------------------------ loop
    def run(self) -> BacktestResult:
        self._prepare()
        cfg, costs = self.cfg, self.costs
        timeline = sorted(set().union(*[set(d.index) for d in self.data.values()]))
        cash = cfg.initial_equity
        open_pos: dict[str, ManagedPosition] = {}
        pending: dict[str, tuple] = {}      # sym -> (SizedOrder, Decision)
        closed: list[ManagedPosition] = []
        decisions: list[Decision] = []
        eq_ts, eq_vals = [], []
        last_close: dict[str, float] = {}

        def approve_add(p: ManagedPosition, add_q: float) -> bool:
            acct = self._account(cash, open_pos, last_close)
            cur = OpenRisk(p.symbol, p.side, p.qty * last_close.get(p.symbol, p.avg_entry), p.current_risk())
            add_risk = max(0.0, p.planned_risk - p.current_risk())   # stop é apertado p/ manter risco <= planejado
            in_profit = (last_close.get(p.symbol, p.avg_entry) - p.avg_entry) * p.side.value > 0
            return self.risk.approve_scale_in(cur, add_risk, acct, in_profit=in_profit).approved

        for ts in timeline:
            pyts: datetime = ts.to_pydatetime()
            # 1) execução de entradas pendentes na abertura
            for sym in list(pending):
                i = self.pos_of[sym].get(ts)
                if i is None:
                    continue
                order, dec = pending.pop(sym)
                a = self.arr[sym]
                o = a["open"][i]
                sig = order.signal
                if (o - sig.stop) * sig.side.value <= 0:
                    decisions.append(Decision(sym, "SKIP", "abertura já além do stop: entrada cancelada", regime=dec.regime))
                    continue
                if not self.risk.trading_allowed():
                    continue
                fill = o + sig.side.value * (o * costs.slippage_bps / 1e4 + costs.slippage_atr_frac * sig.atr)
                mp = ManagedPosition(sig, order.qty, order.leverage, dec.regime, pyts, entry_fractions=cfg.entry_fractions)
                mp.open(pyts, fill, costs)
                cash -= mp.fees
                self.risk.on_execution(o, fill, sig.side, pyts)
                open_pos[sym] = mp

            # 2) gestão das posições abertas nesta barra
            for sym in list(open_pos):
                i = self.pos_of[sym].get(ts)
                if i is None:
                    continue
                p, a = open_pos[sym], self.arr[sym]
                rate = self._funding_rate(sym, ts) if costs.apply_funding else None
                if rate is not None:
                    fpay = p.qty * a["open"][i] * rate * p.side.value   # long paga taxa positiva
                    p.funding += fpay
                    cash -= fpay
                before_gross, before_fees = p.realized_gross, p.fees
                p.simulate_bar(pyts, a["open"][i], a["high"][i], a["low"][i], a["close"][i], a["atr"][i], costs, approve_add)
                cash += (p.realized_gross - before_gross) - (p.fees - before_fees)
                if p.closed:
                    closed.append(p)
                    del open_pos[sym]
                    self.risk.on_trade_closed(p.net_pnl, pyts)
                    if cfg.learn:
                        self.master.learn(p.signal.strategy, p.regime, p.r_multiple)

            # 3) marcação a mercado e risco
            for sym in self.data:
                i = self.pos_of[sym].get(ts)
                if i is not None:
                    last_close[sym] = self.arr[sym]["close"][i]
            equity = cash + sum(p.unrealized(last_close[s]) for s, p in open_pos.items())
            self.risk.update_equity(equity, pyts)
            self.risk.auto_recover(pyts)
            eq_ts.append(ts)
            eq_vals.append(equity)

            # 4) novos sinais no fechamento
            if not self.risk.trading_allowed():
                continue
            if (cfg.trade_start is not None and ts < cfg.trade_start) or (cfg.trade_end is not None and ts >= cfg.trade_end):
                continue
            for sym in self.data:
                i = self.pos_of[sym].get(ts)
                if i is None or i < cfg.warmup_bars or sym in open_pos or sym in pending:
                    continue
                regime = Regime(self.regimes[sym][i])
                sigs = []
                for st in self.strategies:
                    feat = self.feats[sym][st.id]
                    feat.attrs["_cols"] = self.cols[sym][st.id]
                    s = st.signal_at(feat, i, sym)
                    feat.attrs.pop("_cols", None)
                    if s is not None:
                        sigs.append(s)
                if not sigs:
                    continue
                if cfg.use_master:
                    dec = self.master.decide(sym, sigs, regime, mtf_score=self.mtf_score[sym][i])
                else:
                    best = max(sigs, key=lambda s: s.strength)
                    nrr = self.master.net_reward_risk(best)
                    from ..master import family_of
                    dec = Decision(sym, "OPEN" if nrr >= self.master.p.rr_floor(family_of(best.strategy)) else "SKIP",
                                   f"standalone R:R líquido {nrr:.2f}", signal=best, score=best.strength, regime=regime)
                decisions.append(dec)
                if dec.action != "OPEN" or dec.signal is None:
                    continue
                acct = self._account(cash, open_pos, last_close)
                corrs = {s2: self._corr(sym, s2, ts) for s2 in open_pos}
                verdict = self.risk.evaluate(dec.signal, acct, self.filters[sym], corrs,
                                             size_factor=self.master.size_factor(dec.score) if cfg.use_master else 1.0, ts=pyts)
                if verdict.approved and verdict.order:
                    pending[sym] = (verdict.order, dec)
                else:
                    decisions.append(Decision(sym, "SKIP", f"vetado pelo Risk: {verdict.reason}", signal=dec.signal, regime=regime))

        # encerra posições remanescentes no último preço (marcado como fim do teste)
        for sym, p in open_pos.items():
            before_gross, before_fees = p.realized_gross, p.fees
            p.close_all(eq_ts[-1].to_pydatetime(), last_close[sym], costs, "fim do backtest")
            cash += (p.realized_gross - before_gross) - (p.fees - before_fees)
            closed.append(p)
        if eq_vals:
            eq_vals[-1] = cash
        equity = pd.Series(eq_vals, index=pd.DatetimeIndex(eq_ts), name="equity")
        return BacktestResult(trades_frame(closed), equity, decisions, list(self.risk.events), cfg, self.master.tracker.snapshot())

    def _account(self, cash: float, open_pos: dict[str, ManagedPosition], last_close: dict[str, float]) -> AccountState:
        positions, margin = [], 0.0
        for s, p in open_pos.items():
            px = last_close.get(s, p.avg_entry)
            notional = p.qty * px
            m = notional / max(p.leverage, 1)
            margin += m
            positions.append(OpenRisk(s, p.side, notional, p.current_risk(), m))
        equity = cash + sum(p.unrealized(last_close.get(s, p.avg_entry)) for s, p in open_pos.items())
        return AccountState(equity=equity, available_margin=max(0.0, equity - margin), positions=positions)


def trades_frame(positions: list[ManagedPosition]) -> pd.DataFrame:
    rows = []
    for p in positions:
        rows.append({
            "symbol": p.symbol, "strategy": p.signal.strategy, "side": p.side.name, "regime": p.regime.value,
            "opened_at": p.opened_at, "closed_at": p.closed_at, "entry": p.avg_entry, "stop_initial": p.signal.stop,
            "qty_planned": p.planned_qty, "leverage": p.leverage, "gross_pnl": p.realized_gross, "fees": p.fees,
            "funding": p.funding, "net_pnl": p.net_pnl, "r_multiple": p.r_multiple, "planned_risk": p.planned_risk,
            "targets_hit": p.targets_hit, "adds": sum(1 for f in p.fills if f.kind == "ADD"),
            "bars_held": p.bars_held, "close_reason": p.close_reason, "reasons": " | ".join(p.signal.reasons),
        })
    cols = ["symbol", "strategy", "side", "regime", "opened_at", "closed_at", "entry", "stop_initial", "qty_planned", "leverage",
            "gross_pnl", "fees", "funding", "net_pnl", "r_multiple", "planned_risk", "targets_hit", "adds", "bars_held", "close_reason", "reasons"]
    return pd.DataFrame(rows, columns=cols)
