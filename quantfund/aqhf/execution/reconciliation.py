"""Reconciliação do estado interno com a exchange (fonte da verdade).

Executada na inicialização e periodicamente. Qualquer divergência material dispara o circuit
breaker RECONCILIATION (crítico — exige operador). Posições sem stop de proteção são reportadas
como incidente para que o executor recoloque o stop imediatamente.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Discrepancy:
    symbol: str
    kind: str        # UNKNOWN_POSITION | MISSING_POSITION | QTY_MISMATCH | SIDE_MISMATCH | UNPROTECTED
    internal: float
    exchange: float
    detail: str = ""


def reconcile(internal: dict[str, float], exchange_positions: list[dict], open_orders: list[dict],
              qty_tolerance: float = 1e-9) -> list[Discrepancy]:
    """`internal`: {symbol: qty assinada}. `exchange_positions`: linhas do /fapi/v2/positionRisk.
    `open_orders`: linhas do /fapi/v1/openOrders."""
    exch = {p["symbol"]: float(p["positionAmt"]) for p in exchange_positions if abs(float(p["positionAmt"])) > qty_tolerance}
    out: list[Discrepancy] = []
    for sym in sorted(set(internal) | set(exch)):
        i, e = internal.get(sym, 0.0), exch.get(sym, 0.0)
        if abs(i) <= qty_tolerance and abs(e) > qty_tolerance:
            out.append(Discrepancy(sym, "UNKNOWN_POSITION", i, e, "posição na exchange desconhecida internamente"))
        elif abs(e) <= qty_tolerance and abs(i) > qty_tolerance:
            out.append(Discrepancy(sym, "MISSING_POSITION", i, e, "posição interna inexistente na exchange"))
        elif abs(i) > qty_tolerance and (i > 0) != (e > 0):
            out.append(Discrepancy(sym, "SIDE_MISMATCH", i, e))
        elif abs(i - e) > max(qty_tolerance, 1e-6 * abs(e)):
            out.append(Discrepancy(sym, "QTY_MISMATCH", i, e))
    for sym, e in exch.items():
        close_side = "SELL" if e > 0 else "BUY"
        protected = any(o["symbol"] == sym and o.get("side") == close_side and o.get("type") in ("STOP_MARKET", "STOP")
                        and (str(o.get("reduceOnly")).lower() == "true" or str(o.get("closePosition")).lower() == "true")
                        for o in open_orders)
        if not protected:
            out.append(Discrepancy(sym, "UNPROTECTED", internal.get(sym, 0.0), e, "posição sem stop de proteção"))
    return out


def rebuild_state(exchange_positions: list[dict]) -> dict[str, dict]:
    """Reconstrói o estado mínimo operacional a partir da exchange após reinício."""
    state = {}
    for p in exchange_positions:
        amt = float(p["positionAmt"])
        if amt == 0:
            continue
        state[p["symbol"]] = {"qty": amt, "entry": float(p["entryPrice"]),
                              "leverage": int(float(p.get("leverage", 1))), "side": "LONG" if amt > 0 else "SHORT",
                              "liquidation_price": float(p.get("liquidationPrice", 0) or 0)}
    return state
