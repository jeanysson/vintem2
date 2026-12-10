"""Filtros de contrato da Binance (exchangeInfo) com aritmética Decimal.

Nunca arredondar preço/quantidade com float: erros de representação geram rejeição
(-1111 precision / -4014 tick size) na exchange.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_DOWN, ROUND_HALF_UP, ROUND_UP, Decimal


def _d(x: float | str | Decimal) -> Decimal:
    return x if isinstance(x, Decimal) else Decimal(str(x))


@dataclass(frozen=True)
class SymbolFilters:
    symbol: str
    tick_size: Decimal
    step_size: Decimal
    min_qty: Decimal
    max_qty: Decimal
    market_step_size: Decimal
    market_max_qty: Decimal
    min_notional: Decimal
    status: str = "TRADING"
    contract_type: str = "PERPETUAL"
    quote_asset: str = "USDT"
    onboard_date_ms: int = 0

    @classmethod
    def from_exchange_info(cls, s: dict) -> "SymbolFilters":
        f = {x["filterType"]: x for x in s.get("filters", [])}
        lot = f.get("LOT_SIZE", {})
        mlot = f.get("MARKET_LOT_SIZE", lot)
        return cls(
            symbol=s["symbol"],
            tick_size=_d(f["PRICE_FILTER"]["tickSize"]),
            step_size=_d(lot["stepSize"]), min_qty=_d(lot["minQty"]), max_qty=_d(lot["maxQty"]),
            market_step_size=_d(mlot.get("stepSize", lot["stepSize"])), market_max_qty=_d(mlot.get("maxQty", lot["maxQty"])),
            min_notional=_d(f.get("MIN_NOTIONAL", {}).get("notional", "5")),
            status=s.get("status", "TRADING"), contract_type=s.get("contractType", "PERPETUAL"),
            quote_asset=s.get("quoteAsset", "USDT"), onboard_date_ms=int(s.get("onboardDate", 0)),
        )

    def round_price(self, price: float | Decimal, mode: str = "nearest") -> Decimal:
        rounding = {"nearest": ROUND_HALF_UP, "down": ROUND_DOWN, "up": ROUND_UP}[mode]
        p = _d(price)
        return (p / self.tick_size).quantize(Decimal(1), rounding=rounding) * self.tick_size

    def round_qty(self, qty: float | Decimal, market: bool = False) -> Decimal:
        step = self.market_step_size if market else self.step_size
        q = (_d(qty) / step).quantize(Decimal(1), rounding=ROUND_DOWN) * step
        cap = self.market_max_qty if market else self.max_qty
        return min(q, cap)

    def valid_qty(self, qty: Decimal, price: float | Decimal, reduce_only: bool = False) -> tuple[bool, str]:
        if qty < self.min_qty:
            return False, f"qty {qty} < minQty {self.min_qty}"
        if not reduce_only and qty * _d(price) < self.min_notional:
            return False, f"notional {qty * _d(price):.2f} < minNotional {self.min_notional}"
        return True, "ok"


def generic_filters(symbol: str, price: float) -> SymbolFilters:
    """Filtros aproximados para backtest quando exchangeInfo não está disponível."""
    import math
    mag = 10 ** (math.floor(math.log10(price)) - 4)
    tick = Decimal(str(mag)).normalize()
    step = Decimal("0.001") if price > 1000 else Decimal("0.01") if price > 10 else Decimal("1")
    return SymbolFilters(symbol, tick, step, step, Decimal("1e9"), step, Decimal("1e9"), Decimal("5"))
