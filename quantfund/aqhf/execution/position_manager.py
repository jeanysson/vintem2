"""Gestão inteligente de posição — máquina de estados compartilhada entre backtest e live.

Plano de cada posição (vindo do Signal + SizedOrder):
- Entrada inicial = `entry_fractions[0]` da quantidade aprovada; reforço(s) somente quando o
  preço avança `scale_in_trigger_r` R a favor, antes do 1º alvo, com aprovação do Risk, e com
  stop ajustado para que o risco total não exceda o risco planejado. Nunca em prejuízo.
- Alvos parciais (frações definidas pela estratégia).
- Break-even após o alvo N (stop → preço médio + custos).
- Trailing por ATR ativado após o 1º alvo.
- Saída integral por: stop, último alvo, invalidação estrutural, tempo máximo, kill switch.

`simulate_bar` é a versão de simulação (backtest/paper); em live, a exchange executa stops/TPs
e o gestor usa os mesmos métodos de decisão (`trail_stop`, `scale_in_due`, `exit_due`).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable

from ..config import CostModel
from ..core.types import Regime, Side, Signal


@dataclass
class Fill:
    ts: datetime
    kind: str          # ENTRY | ADD | PARTIAL | STOP | TARGET | EXIT
    price: float
    qty: float
    fee: float
    reason: str = ""


@dataclass
class ManagedPosition:
    signal: Signal
    planned_qty: float
    leverage: int
    regime: Regime
    opened_at: datetime
    entry_fractions: tuple[float, ...] = (1.0,)
    scale_in_trigger_r: float = 0.5
    qty: float = 0.0
    avg_entry: float = 0.0
    stop: float = 0.0
    planned_risk: float = 0.0
    targets_hit: int = 0
    adds_done: int = 0
    bars_held: int = 0
    realized_gross: float = 0.0
    fees: float = 0.0
    funding: float = 0.0
    fills: list[Fill] = field(default_factory=list)
    closed: bool = False
    close_reason: str = ""
    closed_at: datetime | None = None
    pending_exit: str = ""
    pending_add: bool = False
    max_favorable: float = 0.0
    max_adverse: float = 0.0

    @property
    def side(self) -> Side:
        return self.signal.side

    @property
    def symbol(self) -> str:
        return self.signal.symbol

    @property
    def net_pnl(self) -> float:
        return self.realized_gross - self.fees - self.funding

    @property
    def r_multiple(self) -> float:
        return self.net_pnl / self.planned_risk if self.planned_risk > 0 else 0.0

    def unrealized(self, price: float) -> float:
        return (price - self.avg_entry) * self.qty * self.side.value

    def current_risk(self) -> float:
        """Perda até o stop atual (0 se o stop já trava lucro)."""
        return max(0.0, (self.avg_entry - self.stop) * self.side.value * self.qty)

    # --------------------------------------------------------------- execução
    def _slip(self, price: float, costs: CostModel, adverse_dir: int) -> float:
        return price + adverse_dir * (price * costs.slippage_bps / 1e4 + costs.slippage_atr_frac * self.signal.atr)

    def open(self, ts: datetime, fill_price: float, costs: CostModel) -> None:
        q = self.planned_qty * self.entry_fractions[0]
        self.qty, self.avg_entry, self.stop = q, fill_price, self.signal.stop
        self.planned_risk = self.planned_qty * abs(self.signal.entry - self.signal.stop)
        fee = fill_price * q * costs.taker_fee
        self.fees += fee
        self.fills.append(Fill(ts, "ENTRY", fill_price, q, fee, "entrada inicial"))

    def _reduce(self, ts: datetime, price: float, q: float, fee_rate: float, kind: str, reason: str) -> None:
        q = min(q, self.qty)
        self.realized_gross += (price - self.avg_entry) * q * self.side.value
        fee = price * q * fee_rate
        self.fees += fee
        self.qty -= q
        self.fills.append(Fill(ts, kind, price, q, fee, reason))
        if self.qty <= 1e-12:
            self.qty, self.closed, self.close_reason, self.closed_at = 0.0, True, reason, ts

    def close_all(self, ts: datetime, price: float, costs: CostModel, reason: str, slip: bool = True) -> None:
        px = self._slip(price, costs, -self.side.value) if slip else price
        self._reduce(ts, px, self.qty, costs.taker_fee, "EXIT", reason)

    # --------------------------------------------------------------- decisões puras
    def trail_stop(self, close: float, atr: float) -> float:
        if self.signal.trailing_atr_mult <= 0 or self.targets_hit < 1:
            return self.stop
        cand = close - self.side.value * self.signal.trailing_atr_mult * atr
        return max(self.stop, cand) if self.side is Side.LONG else min(self.stop, cand)

    def breakeven_stop(self, costs: CostModel) -> float:
        be = self.avg_entry * (1 + self.side.value * 2 * costs.taker_fee)
        return max(self.stop, be) if self.side is Side.LONG else min(self.stop, be)

    def scale_in_due(self, close: float) -> bool:
        if self.adds_done + 1 >= len(self.entry_fractions) or self.targets_hit > 0:
            return False
        r = abs(self.signal.entry - self.signal.stop)
        return (close - self.avg_entry) * self.side.value >= self.scale_in_trigger_r * r * (self.adds_done + 1)

    def exit_due(self, close: float) -> str:
        inv = self.signal.meta.get("invalidation")
        if inv is not None and (close - inv) * self.side.value < 0 and self.targets_hit == 0:
            return "invalidação estrutural"
        if self.signal.max_bars and self.bars_held >= self.signal.max_bars:
            return "tempo máximo"
        return ""

    # --------------------------------------------------------------- simulação
    def simulate_bar(self, ts: datetime, o: float, h: float, l: float, c: float, atr: float, costs: CostModel,
                     approve_add: Callable[["ManagedPosition", float], bool] | None = None) -> None:
        if self.closed:
            return
        s = self.side.value
        if self.pending_exit:
            self.close_all(ts, o, costs, self.pending_exit)
            return
        if self.pending_add:
            self.pending_add = False
            self._execute_add(ts, o, costs, approve_add)
        # 1) stop (pessimista: verificado antes dos alvos)
        gap_through = (o - self.stop) * s <= 0
        hit_stop = (l <= self.stop) if s > 0 else (h >= self.stop)
        if gap_through or hit_stop:
            px = o if gap_through else self.stop
            self._reduce(ts, self._slip(px, costs, -s), self.qty, costs.taker_fee, "STOP",
                         "stop" if self.targets_hit == 0 else "stop móvel/break-even")
            return
        # 2) alvos (ordens LIMIT reduce-only → maker, sem slippage)
        targets = self.signal.targets
        while self.targets_hit < len(targets):
            t = targets[self.targets_hit]
            reached = (h > t.price) if s > 0 else (l < t.price)
            if not reached:
                break
            last = self.targets_hit == len(targets) - 1
            q = self.qty if last else min(self.qty, self.planned_qty * t.fraction)
            self._reduce(ts, t.price, q, costs.maker_fee, "TARGET", f"alvo {self.targets_hit + 1}")
            self.targets_hit += 1
            if self.closed:
                return
            if self.signal.breakeven_after_target and self.targets_hit >= self.signal.breakeven_after_target:
                self.stop = self.breakeven_stop(costs)
        # 3) fim da barra
        self.bars_held += 1
        fav = (h - self.avg_entry) if s > 0 else (self.avg_entry - l)
        adv = (l - self.avg_entry) if s > 0 else (self.avg_entry - h)
        self.max_favorable = max(self.max_favorable, fav)
        self.max_adverse = min(self.max_adverse, adv)
        self.stop = self.trail_stop(c, atr)
        if self.scale_in_due(c):
            self.pending_add = True      # executa na abertura seguinte
        reason = self.exit_due(c)
        if reason:
            self.pending_exit = reason   # executa na abertura seguinte (sem look-ahead)

    def _execute_add(self, ts: datetime, o: float, costs: CostModel,
                     approve_add: Callable[["ManagedPosition", float], bool] | None) -> None:
        s = self.side.value
        add_q = self.planned_qty * self.entry_fractions[self.adds_done + 1]
        self.adds_done += 1
        if (o - self.avg_entry) * s <= 0:
            return  # deixou de estar no lucro: reforço cancelado
        if approve_add is not None and not approve_add(self, add_q):
            return
        px = self._slip(o, costs, s)
        fee = px * add_q * costs.taker_fee
        new_qty = self.qty + add_q
        self.avg_entry = (self.avg_entry * self.qty + px * add_q) / new_qty
        self.qty = new_qty
        self.fees += fee
        tighter = self.avg_entry - s * (self.planned_risk / new_qty)   # risco total <= planejado
        self.stop = max(self.stop, tighter) if s > 0 else min(self.stop, tighter)
        self.fills.append(Fill(ts, "ADD", px, add_q, fee, "reforço com confirmação"))
