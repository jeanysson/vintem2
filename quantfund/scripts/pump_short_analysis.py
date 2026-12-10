"""Análise dos eventos gerados por pump_short_events.py.

1) Estudo de eventos (independe da regra de saída): retorno do SHORT em horizontes fixos e
   excursões adversa (MAE: quanto o preço subiu após a entrada) e favorável (MFE).
2) Simulação de trades com regras do operador: uma posição por token; rearme por regra
   ("após encerrar" ou "após disparar"); custos (taker 0,05% + slippage na entrada e em
   stops/saídas a mercado; maker 0,02% no alvo) e funding real (short recebe taxa positiva).
   Convenção pessimista: na mesma barra, stop antes do alvo; na barra do disparo só a máxima
   conta (a mínima pode ter ocorrido antes da entrada).
Uso: python scripts/pump_short_analysis.py ev_dir out_prefix
"""
from __future__ import annotations

import glob
import itertools
import json
import sys
from dataclasses import dataclass

import numpy as np
import pandas as pd

BAR = 5 * 60 * 10**9
H = {"1h": 12, "4h": 48, "24h": 288, "3d": 864, "7d": 2016}
REARM = {"short_media": ("close", 1), "ifr5": ("fire", 60), "ifr4h": ("fire", 60), "diario": ("fire", 60), "short_ifr": ("close", 1)}
TAKER, MAKER, SLIP = 0.0005, 0.0002, 0.001


WICK_MULT = 2.0
LIQ_CAP = -1.0     # short isolado 1×: liquidação em ~+100% → perda máxima = 100% do notional


def clean_path(path: np.ndarray, entry: float) -> tuple[np.ndarray, bool, int]:
    """Limita pavios anômalos (máxima > 2× max(fech. anterior, fech. atual)).
    Retorna (caminho limpo, disparo_no_pavio, nº de barras corrigidas)."""
    hi, lo, cl = path.copy()
    ref = np.maximum(cl, np.concatenate([[entry], cl[:-1]]))
    bad = hi > WICK_MULT * ref
    trigger_wick = bool(entry > WICK_MULT * min(cl[0], hi[0]) or (bad[0] and entry > WICK_MULT * cl[0]))
    hi = np.where(bad, ref, hi)
    lo = np.where(lo < ref / (WICK_MULT * 2), np.minimum(cl, ref), lo)
    return np.stack([hi, lo, cl]), trigger_wick, int(np.nansum(bad))


def load(ev_dir: str, clean: bool = False):
    evs = []
    for f in sorted(glob.glob(f"{ev_dir}/*.npz")):
        z = np.load(f)
        if int(z["n"]) == 0:
            continue
        sym = f.split("/")[-1][:-4]
        fts, frate = z["f_ts"], z["f_rate"]
        for j in range(int(z["n"])):
            path, entry = z["paths"][j], float(z["entry"][j])
            if clean:
                path, trig_wick, nbad = clean_path(path, entry)
                # disparo causado por pavio: a entrada ficou muito acima do fechamento do próprio candle
                if trig_wick or entry > WICK_MULT * float(z["paths"][j][2][0]):
                    continue
            evs.append({"sym": sym, "ts": int(z["ts"][j]), "rule": str(z["rule"][j]), "entry": entry,
                        "path": path, "qv24": float(z["qv24"][j]), "fts": fts, "frate": frate})
    evs.sort(key=lambda e: (e["ts"], e["sym"]))
    return evs


def event_study(evs) -> pd.DataFrame:
    rows = []
    for e in evs:
        hi, lo, cl = e["path"]
        p = e["entry"]
        r = {"rule": e["rule"], "sym": e["sym"], "ts": pd.Timestamp(e["ts"], tz="UTC"), "qv24_musd": e["qv24"] / 1e6}
        for k, n in H.items():
            c = cl[n - 1] if n - 1 < len(cl) else np.nan
            r[f"ret_{k}"] = -(c / p - 1) if np.isfinite(c) else np.nan       # retorno do short (sem custos)
            r[f"mae_{k}"] = np.nanmax(hi[:n]) / p - 1 if np.isfinite(c) else np.nan
            lo_ = lo[1:n]
            r[f"mfe_{k}"] = 1 - np.nanmin(lo_) / p if np.isfinite(c) and len(lo_) else np.nan
        rows.append(r)
    return pd.DataFrame(rows)


@dataclass(frozen=True)
class ExitModel:
    stop: float | None        # +X% acima do preço médio
    tp: float                 # −Y% abaixo do preço médio
    max_bars: int
    ladder: tuple[float, ...] = (0.0,)   # entradas adicionais a +x% da 1ª (escalonado), pesos iguais

    @property
    def name(self) -> str:
        lad = "" if len(self.ladder) == 1 else " escal." + "/".join(f"+{x:.0%}" for x in self.ladder[1:])
        st = f"stop +{self.stop:.0%}" if self.stop else "sem stop"
        return f"{st} · alvo −{self.tp:.0%} · máx {self.max_bars // 288}d{lad}"


def simulate_trade(e, m: ExitModel):
    """Retorna (retorno líquido sobre o notional TOTAL planejado, barras, motivo, nº entradas)."""
    hi, lo, cl = e["path"]
    p0 = e["entry"]
    w = 1.0 / len(m.ladder)
    levels = [p0 * (1 + x) for x in m.ladder]
    filled = [False] * len(levels)
    filled[0] = True
    n_bars = int(np.sum(np.isfinite(cl)))
    end = min(m.max_bars, n_bars)
    gross, fees, fund = 0.0, (TAKER + SLIP) * w, 0.0
    t0 = e["ts"]
    reason, exit_px, k = "tempo", None, end - 1
    for k in range(end):
        # entradas escalonadas (ordens LIMIT de venda acima): maker
        for i in range(1, len(levels)):
            if not filled[i] and hi[k] >= levels[i]:
                filled[i] = True
                fees += MAKER * w
        q = w * sum(filled)
        avg = sum(l for l, f in zip(levels, filled) if f) / sum(filled)
        if m.stop is not None and hi[k] >= avg * (1 + m.stop):
            exit_px, reason = avg * (1 + m.stop) * (1 + SLIP), "stop"
            fees += TAKER * q
            break
        if k > 0 and lo[k] <= avg * (1 - m.tp):
            exit_px, reason = avg * (1 - m.tp), "alvo"
            fees += MAKER * q
            break
    q = w * sum(filled)
    avg = sum(l for l, f in zip(levels, filled) if f) / sum(filled)
    if exit_px is None:
        exit_px = cl[k] * (1 + SLIP)
        fees += TAKER * q
        if end < m.max_bars and n_bars < m.max_bars:
            reason = "fim dos dados"
    gross = max(q * (avg - exit_px) / avg, LIQ_CAP * q)
    t1 = t0 + (k + 1) * BAR
    msk = (e["fts"] > t0) & (e["fts"] <= t1)
    fund = q * float(np.sum(e["frate"][msk]))        # short recebe funding positivo
    return gross - fees + fund, k + 1, reason, sum(filled), fund, t1


def portfolio(evs, rules: set[str], m: ExitModel, stop_for_sizing: float = 0.20):
    """Cronológico; 1 posição por token; rearme por regra. Retorna trades."""
    busy_until: dict[str, int] = {}
    rearm_at: dict[tuple[str, str], int] = {}
    out = []
    for e in evs:
        if e["rule"] not in rules:
            continue
        key = (e["rule"], e["sym"])
        if e["ts"] < busy_until.get(e["sym"], -1) or e["ts"] < rearm_at.get(key, -1):
            continue
        ret, bars, reason, nfill, fund, t1 = simulate_trade(e, m)
        busy_until[e["sym"]] = t1
        kind, mins = REARM[e["rule"]]
        rearm_at[key] = (t1 if kind == "close" else e["ts"]) + mins * 60 * 10**9
        out.append({"sym": e["sym"], "rule": e["rule"], "ts": pd.Timestamp(e["ts"], tz="UTC"), "ret": ret, "bars": bars,
                    "reason": reason, "entries": nfill, "funding": fund, "qv24_musd": e["qv24"] / 1e6})
    return pd.DataFrame(out)


def stats(t: pd.DataFrame, risk_per_trade: float, stop: float | None) -> dict:
    if t.empty:
        return {"trades": 0}
    r = t["ret"]
    # dimensionamento: notional = risco / distância do stop (sem stop: notional fixo de 5% do patrimônio)
    notional = risk_per_trade / stop if stop else 0.05
    eq = 1 + (r * notional).cumsum()
    dd = float((1 - eq / eq.cummax()).max())
    gains, losses = r[r > 0].sum(), -r[r < 0].sum()
    return {"trades": int(len(t)), "tokens": int(t["sym"].nunique()), "win": float((r > 0).mean()),
            "ret_medio": float(r.mean()), "ret_mediano": float(r.median()), "pf": float(gains / losses) if losses else float("inf"),
            "pior": float(r.min()), "melhor": float(r.max()), "funding_medio": float(t["funding"].mean()),
            "resultado_patrimonio": float(eq.iloc[-1] - 1), "max_dd_patrimonio": dd, "notional_por_trade": notional,
            "motivos": t["reason"].value_counts().to_dict()}


def main() -> None:
    ev_dir, out = sys.argv[1], sys.argv[2]
    clean = len(sys.argv) > 3 and sys.argv[3] == "clean"
    evs = load(ev_dir, clean)
    print(f"eventos carregados: {len(evs)} (filtro de pavio: {clean})")
    es = event_study(evs)
    es.to_csv(out + "_events.csv", index=False)
    summ = es.groupby("rule").agg(eventos=("sym", "size"), tokens=("sym", "nunique"),
                                  **{f"ret_{k}_med": (f"ret_{k}", "mean") for k in H},
                                  **{f"ret_{k}_mediana": (f"ret_{k}", "median") for k in H},
                                  **{f"pct_ganho_{k}": (f"ret_{k}", lambda s: float((s > 0).mean())) for k in ("24h", "3d")},
                                  mae_3d_mediana=("mae_3d", "median"), mae_3d_p90=("mae_3d", lambda s: s.quantile(0.9)),
                                  mae_3d_max=("mae_3d", "max"), mfe_3d_mediana=("mfe_3d", "median"))
    summ.to_csv(out + "_event_summary.csv")
    print(summ.T.round(4).to_string())
    models = [ExitModel(s, tp, mb) for s, tp, mb in itertools.product((0.10, 0.20, 0.30, 0.50, None), (0.05, 0.10, 0.20, 0.30), (288, 864, 2016))]
    models += [ExitModel(0.35, 0.15, 864, (0.0, 0.10, 0.20)), ExitModel(0.50, 0.20, 2016, (0.0, 0.15, 0.30))]
    rows = []
    rule_sets = {r: {r} for r in REARM} | {"todas": set(REARM)}
    for (rs_name, rs), m in itertools.product(rule_sets.items(), models):
        t = portfolio(evs, rs, m)
        s = stats(t, 0.005, m.stop if len(m.ladder) == 1 else m.stop)
        rows.append({"regras": rs_name, "saida": m.name, **{k: v for k, v in s.items() if k != "motivos"}, "motivos": json.dumps(s.get("motivos", {}), ensure_ascii=False)})
    g = pd.DataFrame(rows)
    g.to_csv(out + "_grid.csv", index=False)
    print(f"\n{len(models)} modelos de saída × {len(rule_sets)} conjuntos de regras = {len(g)} combinações")


if __name__ == "__main__":
    main()
