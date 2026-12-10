"""Paper broker: recebe preços reais (book ticker), simula execução localmente, NUNCA envia
ordens à exchange. Implementa a mesma semântica usada na Binance (MARKET, LIMIT, STOP_MARKET
reduce-only, clientOrderId idempotente) para que o loop de trading seja idêntico em todos os modos.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from ..config import CostModel


@dataclass
class PaperOrder:
    client_id: str
    symbol: str
    side: str          # BUY | SELL
    type: str          # MARKET | LIMIT | STOP_MARKET
    qty: float
    price: float | None = None
    stop_price: float | None = None
    reduce_only: bool = False
    status: str = "NEW"
    filled_qty: float = 0.0
    avg_price: float = 0.0


@dataclass
class PaperPosition:
    symbol: str
    qty: float = 0.0           # >0 long, <0 short (one-way mode)
    entry: float = 0.0
    realized: float = 0.0


@dataclass
class PaperBroker:
    balance: float
    costs: CostModel = field(default_factory=CostModel)
    orders: dict[str, PaperOrder] = field(default_factory=dict)
    positions: dict[str, PaperPosition] = field(default_factory=dict)
    quotes: dict[str, tuple[float, float]] = field(default_factory=dict)
    fills: list[dict] = field(default_factory=list)
    fees_paid: float = 0.0

    def on_quote(self, symbol: str, bid: float, ask: float, ts: datetime | None = None) -> list[dict]:
        self.quotes[symbol] = (bid, ask)
        out = []
        for o in list(self.orders.values()):
            if o.symbol != symbol or o.status != "NEW":
                continue
            if o.type == "LIMIT":
                if (o.side == "BUY" and ask <= o.price) or (o.side == "SELL" and bid >= o.price):
                    out.append(self._fill(o, o.price, maker=True, ts=ts))
            elif o.type == "STOP_MARKET":
                mid_trigger = bid if o.side == "SELL" else ask
                if (o.side == "SELL" and mid_trigger <= o.stop_price) or (o.side == "BUY" and mid_trigger >= o.stop_price):
                    out.append(self._fill(o, self._market_price(o.side, symbol), maker=False, ts=ts))
        return out

    def _market_price(self, side: str, symbol: str) -> float:
        bid, ask = self.quotes[symbol]
        px = ask if side == "BUY" else bid
        slip = px * self.costs.slippage_bps / 1e4
        return px + slip if side == "BUY" else px - slip

    def submit(self, o: PaperOrder, ts: datetime | None = None) -> PaperOrder:
        if o.client_id in self.orders:            # idempotência
            return self.orders[o.client_id]
        pos = self.positions.get(o.symbol)
        if o.reduce_only:
            cur = pos.qty if pos else 0.0
            closing = (o.side == "SELL" and cur > 0) or (o.side == "BUY" and cur < 0)
            if not closing:
                o.status = "REJECTED"
                self.orders[o.client_id] = o
                return o
            o.qty = min(o.qty, abs(cur))
        self.orders[o.client_id] = o
        if o.type == "MARKET":
            if o.symbol not in self.quotes:
                o.status = "REJECTED"
                return o
            self._fill(o, self._market_price(o.side, o.symbol), maker=False, ts=ts)
        elif o.symbol in self.quotes:
            self.on_quote(o.symbol, *self.quotes[o.symbol], ts=ts)
        return o

    def cancel(self, client_id: str) -> bool:
        o = self.orders.get(client_id)
        if o and o.status == "NEW":
            o.status = "CANCELED"
            return True
        return False

    def _fill(self, o: PaperOrder, price: float, maker: bool, ts: datetime | None) -> dict:
        signed = o.qty if o.side == "BUY" else -o.qty
        pos = self.positions.setdefault(o.symbol, PaperPosition(o.symbol))
        fee = price * o.qty * (self.costs.maker_fee if maker else self.costs.taker_fee)
        realized = 0.0
        if pos.qty == 0 or (pos.qty > 0) == (signed > 0):
            new = pos.qty + signed
            pos.entry = (pos.entry * abs(pos.qty) + price * abs(signed)) / abs(new)
            pos.qty = new
        else:
            closing = min(abs(signed), abs(pos.qty))
            realized = (price - pos.entry) * closing * (1 if pos.qty > 0 else -1)
            rem = pos.qty + signed
            if abs(rem) < 1e-12:
                pos.qty, pos.entry = 0.0, 0.0
            elif (rem > 0) != (pos.qty > 0):
                pos.qty, pos.entry = rem, price
            else:
                pos.qty = rem
        pos.realized += realized
        self.balance += realized - fee
        self.fees_paid += fee
        o.status, o.filled_qty, o.avg_price = "FILLED", o.qty, price
        f = {"ts": (ts or datetime.now(timezone.utc)).isoformat(), "client_id": o.client_id, "symbol": o.symbol,
             "side": o.side, "qty": o.qty, "price": price, "fee": fee, "maker": maker, "realized": realized}
        self.fills.append(f)
        if pos.qty == 0:   # posição zerada → cancela proteções reduce-only órfãs
            for other in self.orders.values():
                if other.symbol == o.symbol and other.reduce_only and other.status == "NEW":
                    other.status = "CANCELED"
        return f

    def equity(self) -> float:
        u = 0.0
        for s, p in self.positions.items():
            if p.qty and s in self.quotes:
                bid, ask = self.quotes[s]
                u += (((bid + ask) / 2) - p.entry) * p.qty
        return self.balance + u

    def snapshot_positions(self) -> list[dict]:
        """Formato equivalente ao /fapi/v2/positionRisk (campos usados na reconciliação)."""
        return [{"symbol": s, "positionAmt": str(p.qty), "entryPrice": str(p.entry)} for s, p in self.positions.items() if p.qty]
