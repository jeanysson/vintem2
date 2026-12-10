"""Registro de estratégias (Champion/Challenger) com trilha de auditoria.

Regras de transição (validadas em código, não por convenção):
  RESEARCH → CHALLENGER   : requer avaliação WALKFORWARD aprovada (`approve()` sem falhas)
  CHALLENGER → CHAMPION   : requer teste de superioridade aprovado e DD não pior que o Champion
  CHAMPION → RETIRED      : quando substituída ou por deterioração
  * → REJECTED            : falha de critérios
Cada strategy name tem no máximo um CHAMPION.
"""
from __future__ import annotations

import hashlib
from datetime import datetime

import pandas as pd
from sqlalchemy import select

from ..storage.models import AuditRow, EvaluationRow, StrategyRow

ALLOWED = {
    "RESEARCH": {"CHALLENGER", "REJECTED"},
    "CHALLENGER": {"CHAMPION", "REJECTED", "RETIRED"},
    "CHAMPION": {"RETIRED"},
    "REJECTED": set(),
    "RETIRED": set(),
}


def data_hash(data: dict[str, pd.DataFrame]) -> str:
    h = hashlib.sha256()
    for sym in sorted(data):
        d = data[sym]
        h.update(sym.encode())
        h.update(str(d.index[0]).encode() + str(d.index[-1]).encode() + str(len(d)).encode())
        h.update(pd.util.hash_pandas_object(d[["open", "high", "low", "close", "volume"]], index=True).values.tobytes())
    return h.hexdigest()


class StrategyRegistry:
    def __init__(self, session_factory) -> None:
        self.sf = session_factory

    def register(self, name: str, version: str, params: dict, notes: str = "") -> int:
        with self.sf() as s, s.begin():
            row = StrategyRow(name=name, version=version, params=params, status="RESEARCH", notes=notes)
            s.add(row)
            s.flush()
            s.add(AuditRow(actor="research", action="strategy.register", detail={"id": row.id, "name": name, "params": params}))
            return row.id

    def add_evaluation(self, strategy_id: int, kind: str, metrics: dict, dhash: str, n_trials: int = 1,
                       period: tuple[datetime, datetime] | None = None) -> int:
        with self.sf() as s, s.begin():
            row = EvaluationRow(strategy_id=strategy_id, kind=kind, metrics=_jsonable(metrics), data_hash=dhash,
                                n_trials=n_trials, period_start=period[0] if period else None,
                                period_end=period[1] if period else None)
            s.add(row)
            s.flush()
            return row.id

    def total_trials(self, name: str) -> int:
        """Nº total de configurações testadas para `name` — entra no Deflated Sharpe."""
        with self.sf() as s:
            ids = [r.id for r in s.scalars(select(StrategyRow).where(StrategyRow.name == name))]
            if not ids:
                return 0
            return sum(e.n_trials for e in s.scalars(select(EvaluationRow).where(EvaluationRow.strategy_id.in_(ids))))

    def transition(self, strategy_id: int, new_status: str, reason: str, evidence: dict | None = None) -> None:
        with self.sf() as s, s.begin():
            row = s.get(StrategyRow, strategy_id)
            if row is None:
                raise KeyError(strategy_id)
            if new_status not in ALLOWED[row.status]:
                raise ValueError(f"transição {row.status} → {new_status} não permitida")
            if new_status == "CHALLENGER":
                evs = list(s.scalars(select(EvaluationRow).where(EvaluationRow.strategy_id == strategy_id,
                                                                 EvaluationRow.kind == "WALKFORWARD")))
                if not any(e.metrics.get("approved") for e in evs):
                    raise ValueError("promoção a CHALLENGER exige walk-forward aprovado")
            if new_status == "CHAMPION":
                if not (evidence and evidence.get("superior") and evidence.get("dd_not_worse")):
                    raise ValueError("promoção a CHAMPION exige superioridade estatística e DD não pior")
                for champ in s.scalars(select(StrategyRow).where(StrategyRow.name == row.name, StrategyRow.status == "CHAMPION")):
                    champ.status = "RETIRED"
                    s.add(AuditRow(actor="research", action="strategy.retire", detail={"id": champ.id, "by": strategy_id}))
            old = row.status
            row.status = new_status
            s.add(AuditRow(actor="research", action="strategy.transition",
                           detail={"id": strategy_id, "from": old, "to": new_status, "reason": reason, "evidence": _jsonable(evidence or {})}))

    def list(self, status: str | None = None) -> list[dict]:
        with self.sf() as s:
            q = select(StrategyRow)
            if status:
                q = q.where(StrategyRow.status == status)
            return [{"id": r.id, "name": r.name, "version": r.version, "status": r.status, "params": r.params,
                     "created_at": r.created_at.isoformat() if r.created_at else None} for r in s.scalars(q)]


def _jsonable(obj):
    import math
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, float) and not math.isfinite(obj):
        return str(obj)
    if hasattr(obj, "isoformat"):
        return obj.isoformat()
    if hasattr(obj, "item"):
        return obj.item()
    return obj
