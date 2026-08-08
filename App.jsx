import React, { useState, useEffect, useRef, useMemo, useCallback } from "react";
import {
  ResponsiveContainer, AreaChart, Area, BarChart, Bar, LineChart, Line,
  PieChart, Pie, Cell, XAxis, YAxis, Tooltip, CartesianGrid, ReferenceLine,
} from "recharts";
import {
  Home as HomeIcon, ArrowLeftRight, Wallet, Sparkles, User, Bell, Search,
  Plus, TrendingUp, TrendingDown, ChevronRight, ChevronLeft, Check, X, Send,
  Sun, Moon, Repeat, Target, Receipt, Users, ShieldCheck, AlertTriangle,
  Utensils, ShoppingCart, Car, Building2, HeartPulse, Film, ShoppingBag,
  Smartphone, GraduationCap, Banknote, Sparkle, Plane, Landmark, ArrowUpRight,
  ArrowDownLeft, CircleDot, ChevronDown, Loader2, Scissors, PiggyBank, Camera,
} from "lucide-react";

/* ============================================================================
   VINTÉM — sistema de design + dados
   ========================================================================== */

const APP_TODAY = new Date(2026, 6, 28); // relógio mock: 28/jul/2026 (mês cheio p/ demo)

const MONTH_NAME = {
  "2026-05": "Maio", "2026-06": "Junho", "2026-07": "Julho", "2026-08": "Agosto",
  "2026-09": "Setembro", "2026-10": "Outubro",
};

const BRL = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
const fmt = (n) => BRL.format(n);
const fmtShort = (n) => {
  const a = Math.abs(n);
  if (a >= 1000) return (n < 0 ? "-" : "") + "R$ " + (a / 1000).toFixed(a >= 10000 ? 0 : 1).replace(".", ",") + "k";
  return fmt(n);
};

/* ---- categorias (rótulo, cor, ícone) ---- */
const CAT = {
  "Alimentação":     { color: "#C98717", icon: Utensils },
  "Mercado":         { color: "#16624A", icon: ShoppingCart },
  "Transporte":      { color: "#3E7CA8", icon: Car },
  "Moradia":         { color: "#2E8F8A", icon: Building2 },
  "Saúde":           { color: "#BE5A6A", icon: HeartPulse },
  "Lazer":           { color: "#C2603F", icon: Film },
  "Assinaturas":     { color: "#5B6BB0", icon: Repeat },
  "Compras":         { color: "#7E8B3B", icon: ShoppingBag },
  "Serviços":        { color: "#B5657F", icon: Smartphone },
  "Educação":        { color: "#3E8E7E", icon: GraduationCap },
  "Renda":           { color: "#16624A", icon: Banknote },
  "Investimentos":   { color: "#5E8B3A", icon: TrendingUp },
  "Transferências":  { color: "#93A399", icon: ArrowLeftRight },
};
const catColor = (c) => (CAT[c]?.color || "#93A399");
const CatIcon = ({ c, size = 18, color }) => {
  const I = CAT[c]?.icon || CircleDot;
  return <I size={size} color={color || catColor(c)} strokeWidth={2.2} />;
};

const SPENDING_CATS = ["Alimentação", "Mercado", "Transporte", "Moradia", "Saúde", "Lazer", "Assinaturas", "Compras", "Serviços", "Educação"];

/* ---- RNG determinística ---- */
function mulberry32(a) {
  return function () {
    a |= 0; a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/* ---- geração de transações mock (Open Finance simulado) ---- */
const RECURRING = [
  { desc: "Salário", cat: "Renda", amount: 8500, day: 5, acct: "Itaú" },
  { desc: "Aluguel", cat: "Moradia", amount: -2200, day: 10, acct: "Itaú" },
  { desc: "Enel Energia", cat: "Moradia", amount: -186.4, day: 12, acct: "Itaú", vary: 0.15 },
  { desc: "Sabesp Água", cat: "Moradia", amount: -92.3, day: 12, acct: "Itaú", vary: 0.1 },
  { desc: "Vivo Fibra", cat: "Serviços", amount: -99.9, day: 15, acct: "Itaú" },
  { desc: "Netflix", cat: "Assinaturas", amount: -55.9, day: 8, acct: "Cartão Nubank", sub: true },
  { desc: "Spotify", cat: "Assinaturas", amount: -21.9, day: 8, acct: "Cartão Nubank", sub: true },
  { desc: "Amazon Prime", cat: "Assinaturas", amount: -14.9, day: 20, acct: "Cartão Nubank", sub: true },
  { desc: "iCloud+", cat: "Assinaturas", amount: -12.9, day: 2, acct: "Cartão Nubank", sub: true },
  { desc: "HBO Max", cat: "Assinaturas", amount: -29.9, day: 18, acct: "Cartão Nubank", sub: true, lowUse: true },
  { desc: "Smart Fit", cat: "Saúde", amount: -109.9, day: 6, acct: "Cartão Nubank", sub: true, bumpFrom: "2026-08", bumpTo: -129.9 },
  { desc: "Aporte Tesouro", cat: "Investimentos", amount: -800, day: 6, acct: "Investimentos" },
];

const VARIABLE = [
  { desc: "iFood", cat: "Alimentação", n: 9, min: 24, max: 88, acct: "Cartão Nubank" },
  { desc: "Uber", cat: "Transporte", n: 8, min: 11, max: 46, acct: "Cartão Nubank" },
  { desc: "99", cat: "Transporte", n: 3, min: 10, max: 34, acct: "Cartão Nubank" },
  { desc: "Pão de Açúcar", cat: "Mercado", n: 4, min: 78, max: 260, acct: "Cartão Nubank" },
  { desc: "Assaí Atacadista", cat: "Mercado", n: 1, min: 210, max: 430, acct: "Cartão Nubank" },
  { desc: "Padaria Bella", cat: "Alimentação", n: 6, min: 8, max: 32, acct: "Cartão Nubank" },
  { desc: "Drogasil", cat: "Saúde", n: 2, min: 22, max: 140, acct: "Cartão Nubank" },
  { desc: "Posto Shell", cat: "Transporte", n: 3, min: 120, max: 270, acct: "Cartão Nubank" },
  { desc: "Amazon", cat: "Compras", n: 2, min: 39, max: 340, acct: "Cartão Nubank" },
  { desc: "Magalu", cat: "Compras", n: 1, min: 60, max: 520, acct: "Cartão Nubank", rare: 0.5 },
  { desc: "Starbucks", cat: "Alimentação", n: 4, min: 15, max: 38, acct: "Cartão Nubank" },
  { desc: "Cinemark", cat: "Lazer", n: 1, min: 32, max: 74, acct: "Cartão Nubank" },
  { desc: "Bar do Zé", cat: "Alimentação", n: 4, min: 45, max: 190, acct: "Cartão Nubank" },
];

function genTransactions() {
  const rng = mulberry32(20260728);
  const months = ["2026-05", "2026-06", "2026-07"];
  const out = [];
  let id = 1;
  const pad = (x) => String(x).padStart(2, "0");
  for (const mk of months) {
    const [y, m] = mk.split("-").map(Number);
    const maxDay = mk === "2026-07" ? 28 : new Date(y, m, 0).getDate(); // julho até dia 28
    // recorrentes
    for (const r of RECURRING) {
      if (r.day > maxDay) continue;
      let amt = r.amount;
      if (r.bumpFrom && mk >= r.bumpFrom) amt = r.bumpTo;
      if (r.vary) amt = +(amt * (1 + (rng() - 0.5) * 2 * r.vary)).toFixed(2);
      out.push({ id: id++, date: `${mk}-${pad(r.day)}`, desc: r.desc, category: r.cat, amount: amt, account: r.acct, recurring: true, sub: !!r.sub, lowUse: !!r.lowUse });
    }
    // variáveis
    for (const v of VARIABLE) {
      const count = v.n;
      for (let i = 0; i < count; i++) {
        if (v.rare && rng() > v.rare) continue;
        const day = 1 + Math.floor(rng() * maxDay);
        if (day > maxDay) continue;
        const val = -(v.min + rng() * (v.max - v.min));
        out.push({ id: id++, date: `${mk}-${pad(day)}`, desc: v.desc, category: v.cat, amount: +val.toFixed(2), account: v.acct, recurring: false });
      }
    }
  }
  out.sort((a, b) => (a.date < b.date ? 1 : a.date > b.date ? -1 : b.id - a.id));
  return out;
}

/* ---- saldos / patrimônio ---- */
const ACCOUNTS = [
  { name: "Itaú", type: "Conta corrente", balance: 4180.0, brand: "#EC7000" },
  { name: "Nubank", type: "Conta", balance: 1240.5, brand: "#820AD1" },
  { name: "Investimentos", type: "Tesouro + CDB", balance: 44800.0, brand: "#16624A" },
];
const LIABILITIES = [
  { name: "Financiamento do carro", value: 19400.0 },
];
const ASSET_CAR = { name: "Carro (FIPE)", value: 38000.0 };

/* ============================================================================
   SELETORES / lógica derivada
   ========================================================================== */
function useFinance() {
  const [txns, setTxns] = useState(genTransactions);
  const [rules, setRules] = useState([]); // regras aprendidas {match, category}

  const inMonth = (mk) => txns.filter((t) => t.date.startsWith(mk));
  const spendByCat = (mk) => {
    const map = {};
    for (const t of inMonth(mk)) {
      if (t.amount < 0 && SPENDING_CATS.includes(t.category)) map[t.category] = (map[t.category] || 0) + -t.amount;
    }
    return map;
  };
  const monthSpend = (mk) => Object.values(spendByCat(mk)).reduce((a, b) => a + b, 0);

  const cardInvoice = useMemo(() => {
    // fatura em aberto = gastos de julho no Cartão Nubank
    return -inMonth("2026-07").filter((t) => t.account === "Cartão Nubank" && t.amount < 0).reduce((a, t) => a + t.amount, 0);
  }, [txns]);

  const assets = ACCOUNTS.reduce((a, x) => a + x.balance, 0) + ASSET_CAR.value;
  const liabilities = LIABILITIES.reduce((a, x) => a + x.value, 0) + cardInvoice;
  const netWorth = assets - liabilities;
  const liquid = ACCOUNTS.filter((a) => a.type !== "Tesouro + CDB").reduce((a, x) => a + x.balance, 0);

  // orçamento sugerido = média mai+jun
  const suggestedBudget = useMemo(() => {
    const s = {};
    for (const c of SPENDING_CATS) {
      const a = spendByCat("2026-05")[c] || 0;
      const b = spendByCat("2026-06")[c] || 0;
      s[c] = Math.max(50, Math.round(((a + b) / 2) / 10) * 10);
    }
    return s;
  }, [txns]);

  const [budget, setBudget] = useState(null);
  useEffect(() => {
    if (budget) return;
    const b = { ...suggestedBudget };
    b["Alimentação"] = Math.round((b["Alimentação"] || 600) * 0.82); // deixa estourar p/ demo
    b["Lazer"] = Math.round((b["Lazer"] || 200) * 0.7);
    setBudget(b);
  }, [suggestedBudget]);

  // assinaturas
  const subscriptions = useMemo(() => {
    const seen = {};
    for (const t of txns) {
      if (!t.sub) continue;
      if (!seen[t.desc]) seen[t.desc] = { desc: t.desc, category: t.category, charges: [], lowUse: t.lowUse };
      seen[t.desc].charges.push(t);
    }
    return Object.values(seen).map((s) => {
      s.charges.sort((a, b) => (a.date < b.date ? 1 : -1));
      const latest = s.charges[0];
      const prev = s.charges.find((c) => Math.abs(c.amount) !== Math.abs(latest.amount));
      return {
        ...s, monthly: Math.abs(latest.amount), lastDate: latest.date,
        increased: prev ? Math.abs(latest.amount) > Math.abs(prev.amount) : false,
        prevPrice: prev ? Math.abs(prev.amount) : null,
      };
    }).sort((a, b) => b.monthly - a.monthly);
  }, [txns]);

  // previsão de fluxo
  const forecast = useCallback((days) => {
    const disc = txns.filter((t) => !t.recurring && t.amount < 0 && SPENDING_CATS.includes(t.category) && t.date >= "2026-06-01");
    const dayspan = 58; // jun 1 -> jul 28
    const avgDaily = disc.reduce((a, t) => a + -t.amount, 0) / dayspan;
    let bal = liquid;
    const pts = [{ i: 0, label: "hoje", bal }];
    let min = bal, minLabel = "hoje";
    for (let d = 1; d <= days; d++) {
      const date = new Date(APP_TODAY); date.setDate(date.getDate() + d);
      const dom = date.getDate();
      bal -= avgDaily;
      for (const r of RECURRING) {
        if (r.day === dom) {
          let amt = r.amount;
          const mk = `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`;
          if (r.bumpFrom && mk >= r.bumpFrom) amt = r.bumpTo;
          if (r.cat === "Investimentos") continue; // aporte sai da conta mas é poupança; ignora p/ fluxo livre
          bal += amt;
        }
      }
      if (bal < min) { min = bal; minLabel = date.toLocaleDateString("pt-BR", { day: "2-digit", month: "short" }); }
      if (d % 3 === 0 || d === days) pts.push({ i: d, label: date.toLocaleDateString("pt-BR", { day: "2-digit", month: "short" }), bal: Math.round(bal) });
    }
    return { pts, min: Math.round(min), minLabel, end: Math.round(bal), risk: min < 0 };
  }, [txns, liquid]);

  // correção com aprendizado de regra
  const recategorize = (txnId, newCat, applyAll) => {
    setTxns((prev) => {
      const target = prev.find((t) => t.id === txnId);
      if (!target) return prev;
      return prev.map((t) => {
        if (t.id === txnId) return { ...t, category: newCat };
        if (applyAll && t.desc === target.desc) return { ...t, category: newCat };
        return t;
      });
    });
    if (applyAll) {
      const target = txns.find((t) => t.id === txnId);
      if (target) setRules((r) => [{ match: target.desc, category: newCat, ts: Date.now() }, ...r].slice(0, 12));
    }
  };

  return {
    txns, rules, inMonth, spendByCat, monthSpend, cardInvoice, assets, liabilities,
    netWorth, liquid, suggestedBudget, budget, setBudget, subscriptions, forecast, recategorize,
  };
}

/* ============================================================================
   ESTILO GLOBAL — tokens (claro/escuro) + fontes + keyframes
   ========================================================================== */
const GLOBAL_CSS = `
@import url('https://fonts.googleapis.com/css2?family=Poppins:wght@400;500;600;700;800&display=swap');

*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
.vintem, .vintem *{font-family:'Poppins',system-ui,sans-serif}
.disp{font-family:'Poppins',sans-serif;letter-spacing:-0.02em;font-weight:800}
.num{font-family:'Poppins',sans-serif;font-variant-numeric:tabular-nums;letter-spacing:-0.02em}

.vintem[data-theme="light"]{
  --bg:#F4F7F5; --surface:#FFFFFF; --surface2:#EAF0EC; --sunken:#EEF3F0;
  --ink:#0D1117; --ink2:#4A5561; --ink3:#8A94A0; --line:#E2E8E4;
  --brand:#00A862; --brand-ink:#008F66; --brand-tint:#DBF7E9;
  --petal:#00A88F; --petal-tint:#D6F5EF; --lilac:#00A88F;
  --pos:#00A862; --neg:#D64550; --warn:#C98717; --info:#00A88F;
  --shadow:0 1px 2px rgba(13,17,23,.04),0 8px 24px rgba(13,17,23,.07);
  --shadow-lg:0 12px 40px rgba(13,17,23,.14);
}
.vintem[data-theme="dark"]{
  --bg:#0D1117; --surface:#1E232B; --surface2:#252B34; --sunken:#0A0E13;
  --ink:#E6F1EA; --ink2:#9BA6B2; --ink3:#6B7480; --line:#2A313B;
  --brand:#00E676; --brand-ink:#00BFA5; --brand-tint:#0E2A22;
  --petal:#00BFA5; --petal-tint:#0C2A28; --lilac:#00BFA5;
  --pos:#00E676; --neg:#F0616D; --warn:#F0B84E; --info:#00BFA5;
  --shadow:0 1px 2px rgba(0,0,0,.4),0 12px 34px rgba(0,0,0,.5);
  --shadow-lg:0 18px 52px rgba(0,0,0,.6);
}

.vintem{background:var(--bg);color:var(--ink)}
.card{background:var(--surface);border:1px solid var(--line);border-radius:20px;box-shadow:var(--shadow)}
.pill{border-radius:999px}
.press{transition:transform .12s ease, background .15s ease, border-color .15s ease}
.press:active{transform:scale(.975)}
.vintem ::-webkit-scrollbar{width:0;height:0}
.fadein{animation:fadein .4s ease both}
.slideup{animation:slideup .32s cubic-bezier(.2,.9,.3,1) both}
.pop{animation:pop .5s cubic-bezier(.2,1.3,.4,1) both}
@keyframes fadein{from{opacity:0}to{opacity:1}}
@keyframes slideup{from{opacity:0;transform:translateY(14px)}to{opacity:1;transform:translateY(0)}}
@keyframes pop{0%{transform:scale(.7);opacity:0}60%{transform:scale(1.06)}100%{transform:scale(1);opacity:1}}
@keyframes grow{from{stroke-dashoffset:var(--circ)}to{stroke-dashoffset:var(--off)}}
@keyframes shimmer{0%{background-position:-300px 0}100%{background-position:300px 0}}
@keyframes typing{0%,60%,100%{transform:translateY(0);opacity:.4}30%{transform:translateY(-4px);opacity:1}}
@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
.dot{width:6px;height:6px;border-radius:50%;background:var(--ink2);display:inline-block;margin:0 2px}
.dot:nth-child(1){animation:typing 1.2s infinite}
.dot:nth-child(2){animation:typing 1.2s infinite .2s}
.dot:nth-child(3){animation:typing 1.2s infinite .4s}
button{cursor:pointer;border:none;background:none;color:inherit;font:inherit}
button:focus-visible,[tabindex]:focus-visible{outline:2px solid var(--brand);outline-offset:2px}
input,textarea{font:inherit;color:inherit}
`;

/* ============================================================================
   COMPONENTES BASE
   ========================================================================== */
const Money = ({ v, size = 15, weight = 600, color, sign = false }) => {
  const c = color || (v < 0 ? "var(--ink)" : v > 0 ? "var(--pos)" : "var(--ink)");
  const txt = sign && v > 0 ? "+" + fmt(v) : fmt(v);
  return <span className="num" style={{ fontSize: size, fontWeight: weight, color: c }}>{txt}</span>;
};

function Ring({ pct, size = 56, stroke = 7, color = "var(--brand)", track = "var(--surface2)", children }) {
  const r = (size - stroke) / 2;
  const circ = 2 * Math.PI * r;
  const off = circ * (1 - Math.min(pct, 1));
  return (
    <div style={{ position: "relative", width: size, height: size, flexShrink: 0 }}>
      <svg width={size} height={size} style={{ transform: "rotate(-90deg)" }}>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={track} strokeWidth={stroke} />
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={color} strokeWidth={stroke}
          strokeLinecap="round" strokeDasharray={circ}
          style={{ "--circ": circ, "--off": off, animation: "grow .9s ease forwards" }} strokeDashoffset={off} />
      </svg>
      {children && <div style={{ position: "absolute", inset: 0, display: "grid", placeItems: "center" }}>{children}</div>}
    </div>
  );
}

const Btn = ({ children, kind = "primary", onClick, style, small, ...p }) => {
  const base = { borderRadius: 999, fontWeight: 600, fontSize: small ? 13 : 15, padding: small ? "8px 14px" : "13px 18px", display: "inline-flex", alignItems: "center", justifyContent: "center", gap: 8, width: "100%" };
  const kinds = {
    primary: { background: "var(--brand)", color: "#fff" },
    petal: { background: "var(--petal)", color: "#fff" },
    ghost: { background: "var(--surface2)", color: "var(--ink)" },
    outline: { background: "transparent", color: "var(--ink)", border: "1px solid var(--line)" },
  };
  return <button className="press" style={{ ...base, ...kinds[kind], ...style }} onClick={onClick} {...p}>{children}</button>;
};

const Eyebrow = ({ children, color = "var(--ink3)" }) => (
  <div style={{ fontSize: 11, fontWeight: 700, letterSpacing: ".08em", textTransform: "uppercase", color }}>{children}</div>
);

function Sheet({ open, onClose, children, title }) {
  if (!open) return null;
  return (
    <div className="fadein" style={{ position: "absolute", inset: 0, zIndex: 60, display: "flex", flexDirection: "column", justifyContent: "flex-end" }}>
      <div onClick={onClose} style={{ position: "absolute", inset: 0, background: "rgba(0,0,0,.42)", backdropFilter: "blur(2px)" }} />
      <div className="slideup" style={{ position: "relative", background: "var(--surface)", borderTopLeftRadius: 26, borderTopRightRadius: 26, maxHeight: "88%", display: "flex", flexDirection: "column", boxShadow: "var(--shadow-lg)" }}>
        <div style={{ padding: "14px 20px 8px", display: "flex", alignItems: "center", justifyContent: "space-between" }}>
          <div className="disp" style={{ fontSize: 19, fontWeight: 700 }}>{title}</div>
          <button className="press" onClick={onClose} style={{ width: 34, height: 34, borderRadius: 999, background: "var(--surface2)", display: "grid", placeItems: "center" }} aria-label="Fechar"><X size={18} /></button>
        </div>
        <div style={{ overflowY: "auto", padding: "4px 20px 26px" }}>{children}</div>
      </div>
    </div>
  );
}

function Toast({ msg }) {
  if (!msg) return null;
  return (
    <div className="slideup" style={{ position: "absolute", bottom: 96, left: 16, right: 16, zIndex: 80, background: "var(--ink)", color: "var(--bg)", borderRadius: 16, padding: "13px 16px", display: "flex", gap: 10, alignItems: "center", boxShadow: "var(--shadow-lg)" }}>
      <div style={{ width: 26, height: 26, borderRadius: 999, background: "var(--brand)", display: "grid", placeItems: "center", flexShrink: 0 }}><Check size={16} color="#fff" /></div>
      <div style={{ fontSize: 13.5, fontWeight: 500 }}>{msg}</div>
    </div>
  );
}

/* mini chart tooltip */
const TT = ({ active, payload, label, unit = "" }) => {
  if (!active || !payload?.length) return null;
  return (
    <div style={{ background: "var(--ink)", color: "var(--bg)", padding: "7px 10px", borderRadius: 10, fontSize: 12 }}>
      {label != null && <div style={{ opacity: .7, marginBottom: 2 }}>{label}</div>}
      <div className="num" style={{ fontWeight: 700 }}>{unit === "R$" ? fmt(payload[0].value) : payload[0].value}</div>
    </div>
  );
};

/* ============================================================================
   ASSISTENTE DE IA — tools (function calling) sobre os dados mock
   ========================================================================== */
function resolveMonth(m, ctxMonth = "2026-07") {
  if (!m || /atual|esse|este|julho|jul/i.test(m)) return "2026-07";
  if (/junho|jun/i.test(m)) return "2026-06";
  if (/maio|mai/i.test(m)) return "2026-05";
  if (/agosto|ago/i.test(m)) return "2026-08";
  const match = String(m).match(/20\d{2}-\d{2}/);
  return match ? match[0] : ctxMonth;
}

function buildTools() {
  return [
    { name: "resumo_financeiro", description: "Retorna panorama: saldo consolidado (líquido), gasto do mês atual, orçamento total, patrimônio líquido, fatura do cartão.", input_schema: { type: "object", properties: {} } },
    { name: "consultar_gastos", description: "Consulta gastos por período/categoria/estabelecimento. Use para 'quanto gastei com X'.", input_schema: { type: "object", properties: { mes: { type: "string", description: "ex: 'julho', 'junho', '2026-07', 'atual'" }, categoria: { type: "string" }, estabelecimento: { type: "string", description: "ex: 'iFood', 'Uber'" } } } },
    { name: "gastos_por_categoria", description: "Retorna o total gasto em cada categoria no mês informado. Bom para gráfico de pizza.", input_schema: { type: "object", properties: { mes: { type: "string" } } } },
    { name: "status_orcamento", description: "Retorna, por categoria, o orçamento definido, o quanto já foi gasto no mês atual e se estourou.", input_schema: { type: "object", properties: {} } },
    { name: "previsao_fluxo", description: "Projeta o saldo dos próximos N dias e avisa risco de ficar negativo.", input_schema: { type: "object", properties: { dias: { type: "number", enum: [30, 60, 90] } } } },
    { name: "listar_assinaturas", description: "Lista assinaturas recorrentes, custo mensal, aumentos de preço e as pouco usadas.", input_schema: { type: "object", properties: {} } },
    { name: "simular_compra", description: "Simula o impacto de uma compra no orçamento, na sobra do mês e nas metas. Use para 'posso comprar X'.", input_schema: { type: "object", properties: { valor: { type: "number" }, parcelas: { type: "number" }, descricao: { type: "string" } }, required: ["valor"] } },
    { name: "render_grafico", description: "Renderiza um gráfico na conversa. Chame quando um gráfico ajudar a resposta.", input_schema: { type: "object", properties: { tipo: { type: "string", enum: ["pizza", "barra", "linha"] }, titulo: { type: "string" }, dados: { type: "array", items: { type: "object", properties: { label: { type: "string" }, valor: { type: "number" } } } }, unidade: { type: "string" } }, required: ["tipo", "titulo", "dados"] } },
  ];
}

function makeExecutor(fin, goals) {
  const S = fin.spendByCat("2026-07");
  return (name, input) => {
    if (name === "resumo_financeiro") {
      return { saldo_consolidado: fin.liquid, gasto_mes_atual: fin.monthSpend("2026-07"), orcamento_total: Object.values(fin.budget || {}).reduce((a, b) => a + b, 0), patrimonio_liquido: fin.netWorth, fatura_cartao_aberta: fin.cardInvoice, mes: "julho/2026", moeda: "BRL" };
    }
    if (name === "consultar_gastos") {
      const mk = resolveMonth(input.mes);
      let items = fin.inMonth(mk).filter((t) => t.amount < 0);
      if (input.categoria) items = items.filter((t) => t.category.toLowerCase().includes(input.categoria.toLowerCase()));
      if (input.estabelecimento) items = items.filter((t) => t.desc.toLowerCase().includes(input.estabelecimento.toLowerCase()));
      const total = -items.reduce((a, t) => a + t.amount, 0);
      return { mes: MONTH_NAME[mk], total, qtd: items.length, itens: items.slice(0, 12).map((t) => ({ data: t.date, estabelecimento: t.desc, valor: t.amount, categoria: t.category })) };
    }
    if (name === "gastos_por_categoria") {
      const mk = resolveMonth(input.mes);
      const bc = fin.spendByCat(mk);
      return { mes: MONTH_NAME[mk], por_categoria: Object.entries(bc).sort((a, b) => b[1] - a[1]).map(([k, v]) => ({ categoria: k, total: +v.toFixed(2) })) };
    }
    if (name === "status_orcamento") {
      const b = fin.budget || {};
      return { mes: "julho/2026", categorias: SPENDING_CATS.map((c) => ({ categoria: c, orcamento: b[c] || 0, gasto: +(S[c] || 0).toFixed(2), estourou: (S[c] || 0) > (b[c] || 0) })) };
    }
    if (name === "previsao_fluxo") {
      const f = fin.forecast(input.dias || 30);
      return { dias: input.dias || 30, saldo_hoje: fin.liquid, menor_saldo: f.min, data_menor_saldo: f.minLabel, saldo_final: f.end, risco_negativo: f.risk, pontos: f.pts.map((p) => ({ dia: p.label, saldo: Math.round(p.bal) })) };
    }
    if (name === "listar_assinaturas") {
      const total = fin.subscriptions.reduce((a, s) => a + s.monthly, 0);
      return { total_mensal: +total.toFixed(2), total_anual: +(total * 12).toFixed(2), assinaturas: fin.subscriptions.map((s) => ({ nome: s.desc, mensal: s.monthly, aumentou: s.increased, preco_anterior: s.prevPrice, pouco_usada: !!s.lowUse })) };
    }
    if (name === "simular_compra") {
      const v = input.valor; const par = input.parcelas || 1; const mensal = v / par;
      const sobra = fin.liquid - fin.monthSpend("2026-07");
      const f30 = fin.forecast(30);
      const semAfeta = f30.min; const comAfeta = f30.min - mensal;
      const g = goals[0];
      return {
        valor: v, parcelas: par, valor_mensal: +mensal.toFixed(2),
        saldo_livre_estimado_mes: +sobra.toFixed(2),
        menor_saldo_30d_sem_compra: semAfeta,
        menor_saldo_30d_com_compra: +comAfeta.toFixed(2),
        fica_negativo: comAfeta < 0,
        impacto_meta: g ? { meta: g.name, atraso_meses_aprox: +(mensal / (g.monthly || 500)).toFixed(1) } : null,
        recomendacao_dados: comAfeta < 0 ? "compra deixaria o saldo negativo em 30 dias" : par > 1 ? "cabe se parcelado" : "cabe à vista com folga",
      };
    }
    if (name === "render_grafico") return { ok: true };
    return { erro: "ferramenta desconhecida" };
  };
}

async function askVintem({ userText, apiMessages, tools, system, executor, onChart }) {
  const msgs = [...apiMessages, { role: "user", content: userText }];
  let answer = "";
  for (let round = 0; round < 6; round++) {
    const res = await fetch("/api/chat", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ max_tokens: 1000, system, tools, messages: msgs }),
    });
    if (!res.ok) throw new Error("api " + res.status);
    const data = await res.json();
    const content = data.content || [];
    for (const b of content) if (b.type === "text" && b.text.trim()) answer = b.text;
    const toolUses = content.filter((b) => b.type === "tool_use");
    if (data.stop_reason !== "tool_use" || toolUses.length === 0) {
      msgs.push({ role: "assistant", content });
      return { answer, apiMessages: msgs };
    }
    msgs.push({ role: "assistant", content });
    const results = [];
    for (const tu of toolUses) {
      let out;
      try { out = executor(tu.name, tu.input || {}); } catch (e) { out = { erro: String(e) }; }
      if (tu.name === "render_grafico") onChart({ tipo: tu.input.tipo, titulo: tu.input.titulo, dados: tu.input.dados, unidade: tu.input.unidade });
      results.push({ type: "tool_result", tool_use_id: tu.id, content: JSON.stringify(out) });
    }
    msgs.push({ role: "user", content: results });
  }
  return { answer: answer || "Não consegui concluir a análise.", apiMessages: msgs };
}

/* ============================================================================
   TELAS
   ========================================================================== */

/* ---------- HOME ---------- */
function Home({ fin, goals, go, openSheet, theme }) {
  const spend = fin.monthSpend("2026-07");
  const budgetTotal = Object.values(fin.budget || {}).reduce((a, b) => a + b, 0);
  const pctBudget = budgetTotal ? spend / budgetTotal : 0;
  const lastSpend = fin.monthSpend("2026-06");
  const f30 = fin.forecast(30);
  const invest = ACCOUNTS.filter((a) => a.type === "Tesouro + CDB").reduce((s, a) => s + a.balance, 0);
  const emprestimos = fin.liabilities - fin.cardInvoice;
  const visao = [
    { label: "Disponível", value: fin.liquid, pos: true, icon: Wallet },
    { label: "Investimentos", value: invest, pos: true, icon: TrendingUp },
    { label: "Cartões", value: -fin.cardInvoice, pos: false, icon: Receipt },
    { label: "Empréstimos", value: -emprestimos, pos: false, icon: Landmark },
  ];

  // 3 insights automáticos
  const jul = fin.spendByCat("2026-07"), jun = fin.spendByCat("2026-06");
  const alimUp = jun["Alimentação"] ? ((jul["Alimentação"] - jun["Alimentação"]) / jun["Alimentação"]) * 100 : 0;
  const insights = [
    { t: "petal", icon: TrendingUp, title: `Alimentação subiu ${alimUp > 0 ? "+" : ""}${alimUp.toFixed(0)}%`, body: `${fmt(jul["Alimentação"] || 0)} em julho vs ${fmt(jun["Alimentação"] || 0)} em junho. iFood puxou a alta.` },
    { t: "warn", icon: AlertTriangle, title: "Smart Fit vai aumentar", body: "De R$ 109,90 para R$ 129,90 a partir de agosto (+18%). Quer avaliar planos?" },
    { t: f30.risk ? "neg" : "brand", icon: PiggyBank, title: f30.risk ? "Atenção com os próximos 30 dias" : "Fluxo saudável nos próximos 30 dias", body: f30.risk ? `Menor saldo previsto: ${fmt(f30.min)} em ${f30.minLabel}.` : `Menor saldo previsto: ${fmt(f30.min)}. Sobra estimada de ${fmt(f30.end - fin.liquid + spend)} este mês.` },
  ];
  const tint = { petal: "var(--petal)", warn: "var(--warn)", neg: "var(--neg)", brand: "var(--brand)" };

  return (
    <div style={{ padding: "8px 16px 24px" }}>
      {/* Patrimônio líquido */}
      <div className="card" style={{ padding: 20, borderRadius: 24, marginBottom: 14, background: theme === "dark" ? "linear-gradient(160deg,#12261d,#161b22)" : "linear-gradient(160deg,#FFFFFF,#EAF6EF)", overflow: "hidden" }}>
        <Eyebrow>Patrimônio líquido</Eyebrow>
        <div className="num disp" style={{ fontSize: 38, fontWeight: 800, margin: "4px 0 2px", letterSpacing: "-.03em" }}>{fmt(fin.netWorth)}</div>
        <div style={{ fontSize: 13, color: "var(--pos)", display: "flex", alignItems: "center", gap: 4, fontWeight: 600 }}><ArrowUpRight size={15} /> +8,42% vs mês anterior</div>
        <svg viewBox="0 0 300 70" preserveAspectRatio="none" style={{ width: "100%", height: 54, marginTop: 10, display: "block" }}>
          <defs><linearGradient id="spark" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="var(--brand)" stopOpacity="0.35" /><stop offset="1" stopColor="var(--brand)" stopOpacity="0" /></linearGradient></defs>
          <path d="M0,55 L25,50 L50,53 L75,41 L100,45 L125,33 L150,37 L175,25 L200,29 L225,17 L250,21 L275,10 L300,6 L300,70 L0,70 Z" fill="url(#spark)" />
          <path d="M0,55 L25,50 L50,53 L75,41 L100,45 L125,33 L150,37 L175,25 L200,29 L225,17 L250,21 L275,10 L300,6" fill="none" stroke="var(--brand)" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </div>

      {/* Visão geral */}
      <div className="card" style={{ padding: 4, borderRadius: 20, marginBottom: 14 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", padding: "12px 14px 8px" }}>
          <div className="disp" style={{ fontSize: 16, fontWeight: 700 }}>Visão geral</div>
          <span style={{ fontSize: 11, color: "var(--ink3)" }}>Atualizado agora</span>
        </div>
        {visao.map((r, i) => { const I = r.icon; return (
          <div key={r.label} className="press" onClick={() => openSheet(r.label === "Cartões" ? "subs" : "networth")} style={{ display: "flex", alignItems: "center", gap: 12, padding: "11px 14px", borderTop: i === 0 ? "none" : "1px solid var(--line)" }}>
            <div style={{ width: 34, height: 34, borderRadius: 10, background: r.pos ? "var(--brand-tint)" : "var(--petal-tint)", display: "grid", placeItems: "center", flexShrink: 0 }}><I size={17} color={r.pos ? "var(--brand)" : "var(--neg)"} /></div>
            <div style={{ flex: 1, fontSize: 14, fontWeight: 500 }}>{r.label}</div>
            <div className="num" style={{ fontSize: 15, fontWeight: 700, color: r.value < 0 ? "var(--neg)" : "var(--ink)" }}>{r.value < 0 ? "−" : ""}{fmt(Math.abs(r.value))}</div>
          </div>
        ); })}
      </div>

      {/* Fluxo de caixa futuro */}
      <div className="card press" onClick={() => openSheet("forecast")} style={{ padding: 18, borderRadius: 20, marginBottom: 14 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
          <div>
            <div className="disp" style={{ fontSize: 16, fontWeight: 700 }}>Fluxo de caixa futuro</div>
            <div style={{ fontSize: 11.5, color: "var(--ink3)", marginTop: 1 }}>Próximos 30 dias</div>
          </div>
          <ChevronRight size={18} color="var(--ink3)" />
        </div>
        <div style={{ margin: "10px 0 12px" }}>
          <Eyebrow>Saldo projetado</Eyebrow>
          <div className="num disp" style={{ fontSize: 24, fontWeight: 800, color: f30.risk ? "var(--neg)" : "var(--ink)" }}>{fmt(f30.end)}</div>
        </div>
        <div style={{ display: "flex", alignItems: "flex-end", gap: 4, height: 54 }}>
          {(() => { const pts = f30.pts.filter((_, i) => i % 2 === 0).slice(0, 15); const max = Math.max.apply(null, pts.map((p) => Math.abs(p.bal)).concat([1])); return pts.map((p, i) => (
            <div key={i} style={{ flex: 1, height: `${Math.max(8, (Math.abs(p.bal) / max) * 100)}%`, background: p.bal < 0 ? "var(--neg)" : "var(--brand)", borderRadius: 4, opacity: 0.5 + 0.5 * (i / pts.length) }} />
          )); })()}
        </div>
      </div>

      {/* metas */}

      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", margin: "4px 2px 10px" }}>
        <div className="disp" style={{ fontSize: 17, fontWeight: 700 }}>Suas metas</div>
        <button className="press" onClick={() => openSheet("goals")} style={{ fontSize: 13, color: "var(--brand)", fontWeight: 600, display: "flex", alignItems: "center", gap: 2 }}>Ver todas <ChevronRight size={15} /></button>
      </div>
      <div style={{ display: "flex", gap: 12, overflowX: "auto", margin: "0 -16px", padding: "0 16px 6px" }}>
        {goals.map((g) => {
          const pct = g.saved / g.target;
          return (
            <div key={g.name} className="card press" onClick={() => openSheet("goals")} style={{ minWidth: 190, padding: 15, borderRadius: 18 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
                <Ring pct={pct} size={48} stroke={6} color={g.color}>
                  <span style={{ fontSize: 16 }}>{g.emoji}</span>
                </Ring>
                <div>
                  <div style={{ fontSize: 13.5, fontWeight: 600 }}>{g.name}</div>
                  <div className="num" style={{ fontSize: 12, color: "var(--ink2)" }}>{fmtShort(g.saved)} / {fmtShort(g.target)}</div>
                </div>
              </div>
              <div style={{ marginTop: 10, height: 5, borderRadius: 999, background: "var(--surface2)", overflow: "hidden" }}>
                <div style={{ height: "100%", width: `${pct * 100}%`, background: g.color, borderRadius: 999 }} />
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

/* ---------- TRANSAÇÕES ---------- */
function Transacoes({ fin, toast }) {
  const [q, setQ] = useState("");
  const [edit, setEdit] = useState(null);
  const [newCat, setNewCat] = useState(null);
  const [applyAll, setApplyAll] = useState(true);

  const list = fin.txns.filter((t) => t.date >= "2026-07-01" && (!q || t.desc.toLowerCase().includes(q.toLowerCase()) || t.category.toLowerCase().includes(q.toLowerCase())));
  const groups = {};
  for (const t of list) (groups[t.date] = groups[t.date] || []).push(t);
  const dayLabel = (d) => new Date(d + "T12:00").toLocaleDateString("pt-BR", { weekday: "short", day: "2-digit", month: "short" });
  const similarCount = edit ? fin.txns.filter((t) => t.desc === edit.desc).length : 0;

  const save = () => {
    fin.recategorize(edit.id, newCat, applyAll && similarCount > 1);
    toast(applyAll && similarCount > 1 ? `Regra criada: ${edit.desc} → ${newCat}. Aplicada a ${similarCount} lançamentos.` : "Categoria atualizada.");
    setEdit(null);
  };

  return (
    <div style={{ padding: "6px 16px 24px" }}>
      <div style={{ display: "flex", alignItems: "center", gap: 8, background: "var(--surface)", border: "1px solid var(--line)", borderRadius: 14, padding: "10px 14px", marginBottom: 8 }}>
        <Search size={17} color="var(--ink3)" />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Buscar lançamento ou categoria" style={{ border: "none", background: "none", outline: "none", flex: 1, fontSize: 14 }} />
        {q && <button onClick={() => setQ("")}><X size={16} color="var(--ink3)" /></button>}
      </div>

      {list.length === 0 && (
        <div style={{ textAlign: "center", padding: "48px 20px", color: "var(--ink2)" }}>
          <Search size={30} color="var(--ink3)" />
          <div className="disp" style={{ fontSize: 16, fontWeight: 600, marginTop: 10, color: "var(--ink)" }}>Nada por aqui</div>
          <div style={{ fontSize: 13 }}>Nenhum lançamento combina com “{q}”.</div>
        </div>
      )}

      {Object.entries(groups).map(([date, items]) => (
        <div key={date}>
          <div style={{ display: "flex", justifyContent: "space-between", padding: "16px 4px 8px", fontSize: 12, color: "var(--ink2)", fontWeight: 600, textTransform: "capitalize" }}>
            <span>{dayLabel(date)}</span>
            <Money v={items.reduce((a, t) => a + t.amount, 0)} size={12} weight={600} color="var(--ink2)" sign />
          </div>
          <div className="card" style={{ borderRadius: 18, overflow: "hidden" }}>
            {items.map((t, i) => (
              <button key={t.id} className="press" onClick={() => { setEdit(t); setNewCat(t.category); setApplyAll(true); }} style={{ width: "100%", display: "flex", alignItems: "center", gap: 12, padding: "12px 14px", borderTop: i ? "1px solid var(--line)" : "none", textAlign: "left" }}>
                <div style={{ width: 38, height: 38, borderRadius: 11, background: `color-mix(in srgb, ${catColor(t.category)} 14%, transparent)`, display: "grid", placeItems: "center", flexShrink: 0 }}><CatIcon c={t.category} size={19} /></div>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ fontSize: 14.5, fontWeight: 600, display: "flex", alignItems: "center", gap: 6 }}>
                    {t.desc}
                    {t.recurring && <Repeat size={12} color="var(--ink3)" />}
                  </div>
                  <div style={{ fontSize: 12, color: "var(--ink2)" }}>{t.category} · {t.account}</div>
                </div>
                <Money v={t.amount} size={14.5} weight={700} color={t.amount > 0 ? "var(--pos)" : "var(--ink)"} sign />
              </button>
            ))}
          </div>
        </div>
      ))}

      <Sheet open={!!edit} onClose={() => setEdit(null)} title="Ajustar categoria">
        {edit && (
          <>
            <div style={{ display: "flex", alignItems: "center", gap: 12, marginBottom: 16 }}>
              <div style={{ width: 44, height: 44, borderRadius: 12, background: `color-mix(in srgb, ${catColor(newCat)} 14%, transparent)`, display: "grid", placeItems: "center" }}><CatIcon c={newCat} size={22} /></div>
              <div>
                <div style={{ fontWeight: 700, fontSize: 16 }}>{edit.desc}</div>
                <Money v={edit.amount} size={13} color="var(--ink2)" />
              </div>
            </div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginBottom: 16 }}>
              {SPENDING_CATS.concat(["Transferências"]).map((c) => (
                <button key={c} onClick={() => setNewCat(c)} className="press pill" style={{ display: "flex", alignItems: "center", gap: 6, padding: "8px 12px", fontSize: 13, fontWeight: 600, border: `1.5px solid ${newCat === c ? catColor(c) : "var(--line)"}`, background: newCat === c ? `color-mix(in srgb, ${catColor(c)} 12%, transparent)` : "transparent", color: newCat === c ? catColor(c) : "var(--ink2)" }}>
                  <CatIcon c={c} size={14} color={newCat === c ? catColor(c) : "var(--ink3)"} />{c}
                </button>
              ))}
            </div>
            {similarCount > 1 && (
              <button onClick={() => setApplyAll((v) => !v)} className="press" style={{ width: "100%", display: "flex", alignItems: "center", gap: 12, padding: 14, borderRadius: 14, background: "var(--brand-tint)", marginBottom: 14, textAlign: "left" }}>
                <div style={{ width: 24, height: 24, borderRadius: 7, background: applyAll ? "var(--brand)" : "transparent", border: `2px solid ${applyAll ? "var(--brand)" : "var(--ink3)"}`, display: "grid", placeItems: "center", flexShrink: 0 }}>{applyAll && <Check size={15} color="#fff" />}</div>
                <div>
                  <div style={{ fontSize: 13.5, fontWeight: 600, color: "var(--brand-ink)" }}>Criar regra para “{edit.desc}”</div>
                  <div style={{ fontSize: 12, color: "var(--ink2)" }}>Aplica a todos os {similarCount} lançamentos, agora e no futuro.</div>
                </div>
              </button>
            )}
            <Btn onClick={save}>Salvar categoria</Btn>
          </>
        )}
      </Sheet>
    </div>
  );
}

/* ---------- ORÇAMENTO ---------- */
function Orcamento({ fin, toast }) {
  const spend = fin.spendByCat("2026-07");
  const b = fin.budget || {};
  const cats = SPENDING_CATS.filter((c) => (b[c] || 0) > 0 || (spend[c] || 0) > 0).sort((a, c) => (spend[c] || 0) / (b[c] || 1) - (spend[a] || 0) / (b[a] || 1));
  const totalB = Object.values(b).reduce((a, x) => a + x, 0);
  const totalS = Object.values(spend).reduce((a, x) => a + x, 0);
  const suggestedDiff = SPENDING_CATS.some((c) => (b[c] || 0) !== (fin.suggestedBudget[c] || 0));

  return (
    <div style={{ padding: "6px 16px 24px" }}>
      <div className="card" style={{ padding: 18, borderRadius: 20, marginBottom: 14 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-end", marginBottom: 12 }}>
          <div>
            <Eyebrow>Julho · usado</Eyebrow>
            <Money v={-totalS} size={26} weight={800} color="var(--ink)" />
          </div>
          <div style={{ textAlign: "right" }}>
            <div style={{ fontSize: 12, color: "var(--ink2)" }}>Orçamento</div>
            <span className="num" style={{ fontSize: 15, fontWeight: 600 }}>{fmt(totalB)}</span>
          </div>
        </div>
        <div style={{ height: 10, borderRadius: 999, background: "var(--surface2)", overflow: "hidden", display: "flex" }}>
          <div style={{ height: "100%", width: `${Math.min(totalS / totalB, 1) * 100}%`, background: totalS > totalB ? "var(--neg)" : "var(--brand)", borderRadius: 999 }} />
        </div>
        <div style={{ fontSize: 12.5, color: "var(--ink2)", marginTop: 8 }}>Restam <b className="num" style={{ color: totalB - totalS < 0 ? "var(--neg)" : "var(--pos)" }}>{fmt(totalB - totalS)}</b> para o resto do mês.</div>
      </div>

      {suggestedDiff && (
        <div className="card" style={{ padding: 14, borderRadius: 16, marginBottom: 14, display: "flex", gap: 12, alignItems: "center", background: "var(--brand-tint)", border: "none" }}>
          <Sparkles size={20} color="var(--brand)" />
          <div style={{ flex: 1, fontSize: 12.5, color: "var(--brand-ink)" }}>O Vintém sugere ajustar seu orçamento pela média dos últimos meses.</div>
          <button className="press pill" onClick={() => { fin.setBudget({ ...fin.suggestedBudget }); toast("Orçamento ajustado pela sugestão do Vintém."); }} style={{ padding: "8px 14px", background: "var(--brand)", color: "#fff", fontSize: 13, fontWeight: 600 }}>Aplicar</button>
        </div>
      )}

      {cats.map((c) => {
        const s = spend[c] || 0, lim = b[c] || 0, pct = lim ? s / lim : 0, over = s > lim;
        return (
          <div key={c} className="card" style={{ padding: "13px 15px", borderRadius: 16, marginBottom: 10 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 11, marginBottom: 9 }}>
              <div style={{ width: 34, height: 34, borderRadius: 10, background: `color-mix(in srgb, ${catColor(c)} 14%, transparent)`, display: "grid", placeItems: "center" }}><CatIcon c={c} size={18} /></div>
              <div style={{ flex: 1 }}>
                <div style={{ fontSize: 14, fontWeight: 600 }}>{c}</div>
                <div className="num" style={{ fontSize: 12, color: "var(--ink2)" }}>{fmt(s)} de {fmt(lim)}</div>
              </div>
              <div className="num" style={{ fontSize: 13, fontWeight: 700, color: over ? "var(--neg)" : "var(--ink2)" }}>{Math.round(pct * 100)}%</div>
            </div>
            <div style={{ height: 7, borderRadius: 999, background: "var(--surface2)", overflow: "hidden" }}>
              <div style={{ height: "100%", width: `${Math.min(pct, 1) * 100}%`, background: over ? "var(--neg)" : catColor(c), borderRadius: 999 }} />
            </div>
            {over && <div style={{ fontSize: 11.5, color: "var(--neg)", marginTop: 6, display: "flex", alignItems: "center", gap: 4 }}><AlertTriangle size={12} /> Estourou {fmt(s - lim)}</div>}
          </div>
        );
      })}
    </div>
  );
}

/* ---------- ASSISTENTE IA ---------- */
function ChartBlock({ chart, theme }) {
  const colors = ["#16624A", "#C98717", "#3E7CA8", "#2E8F8A", "#7E8B3B", "#C2603F", "#8A5A83", "#9A6410"];
  const data = (chart.dados || []).map((d, i) => ({ name: d.label, value: d.valor, fill: colors[i % colors.length] }));
  const money = chart.unidade === "R$" || chart.unidade === "BRL";
  return (
    <div style={{ height: 190, marginTop: 8 }}>
      <div style={{ fontSize: 12, fontWeight: 700, marginBottom: 6, color: "var(--ink2)" }}>{chart.titulo}</div>
      <ResponsiveContainer width="100%" height="100%">
        {chart.tipo === "pizza" ? (
          <PieChart>
            <Pie data={data} dataKey="value" nameKey="name" innerRadius={38} outerRadius={62} paddingAngle={2}>
              {data.map((d, i) => <Cell key={i} fill={d.fill} />)}
            </Pie>
            <Tooltip content={<TT unit={money ? "R$" : ""} />} />
          </PieChart>
        ) : chart.tipo === "linha" ? (
          <LineChart data={data} margin={{ left: -18, right: 8, top: 6 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--line)" />
            <XAxis dataKey="name" tick={{ fontSize: 10, fill: "var(--ink3)" }} />
            <YAxis tick={{ fontSize: 10, fill: "var(--ink3)" }} tickFormatter={fmtShort} />
            <Tooltip content={<TT unit={money ? "R$" : ""} />} />
            <Line type="monotone" dataKey="value" stroke="var(--brand)" strokeWidth={2.5} dot={false} />
          </LineChart>
        ) : (
          <BarChart data={data} margin={{ left: -18, right: 8, top: 6 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--line)" vertical={false} />
            <XAxis dataKey="name" tick={{ fontSize: 9.5, fill: "var(--ink3)" }} interval={0} angle={-18} textAnchor="end" height={40} />
            <YAxis tick={{ fontSize: 10, fill: "var(--ink3)" }} tickFormatter={fmtShort} />
            <Tooltip content={<TT unit={money ? "R$" : ""} />} cursor={{ fill: "var(--surface2)" }} />
            <Bar dataKey="value" radius={[6, 6, 0, 0]}>{data.map((d, i) => <Cell key={i} fill={d.fill} />)}</Bar>
          </BarChart>
        )}
      </ResponsiveContainer>
    </div>
  );
}

function Assistente({ fin, goals, theme }) {
  const [messages, setMessages] = useState([
    { role: "assistant", text: "Oi! Sou o Vintém. Pergunta o que quiser sobre suas finanças — eu consulto seus lançamentos de verdade e te mostro os números." },
  ]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const apiRef = useRef([]);
  const scrollRef = useRef(null);
  const tools = useMemo(() => buildTools(), []);
  const executor = useMemo(() => makeExecutor(fin, goals), [fin.txns, fin.budget]);

  const system = `Você é o Vintém, assistente financeiro brasileiro dentro de um app de finanças pessoais. Hoje é 28/07/2026. Todos os valores são em Reais (BRL). 
Regras: responda em português do Brasil, tom próximo e claro, sem jargão. Seja concisa (2 a 5 frases). NUNCA invente números — sempre use as ferramentas para buscar os dados reais do usuário antes de responder valores. Formate dinheiro como R$ 1.234,56. Quando um gráfico ajudar (comparações, categorias, evolução, previsão), chame render_grafico com unidade "R$" quando forem valores. Para "posso comprar X", use simular_compra e dê uma recomendação honesta baseada nos dados.`;

  useEffect(() => { scrollRef.current?.scrollTo({ top: 9e9, behavior: "smooth" }); }, [messages, busy]);

  const send = async (text) => {
    const q = (text ?? input).trim();
    if (!q || busy) return;
    setInput("");
    setMessages((m) => [...m, { role: "user", text: q }]);
    setBusy(true);
    const charts = [];
    try {
      const { answer, apiMessages } = await askVintem({
        userText: q, apiMessages: apiRef.current, tools, system, executor,
        onChart: (c) => charts.push(c),
      });
      apiRef.current = apiMessages;
      setMessages((m) => [...m, { role: "assistant", text: answer, charts }]);
    } catch (e) {
      setMessages((m) => [...m, { role: "assistant", text: "Não consegui falar com o motor de IA agora. Tenta de novo em instantes.", error: true }]);
    } finally { setBusy(false); }
  };

  const chips = ["Quanto gastei com iFood em julho?", "Meus gastos por categoria", "Posso comprar um notebook de R$ 4.500?", "Vou ficar no vermelho em 30 dias?", "Quais assinaturas posso cancelar?"];

  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100%" }}>
      <div ref={scrollRef} style={{ flex: 1, overflowY: "auto", padding: "10px 16px 8px" }}>
        {messages.map((m, i) => (
          <div key={i} className="fadein" style={{ display: "flex", justifyContent: m.role === "user" ? "flex-end" : "flex-start", marginBottom: 12 }}>
            {m.role === "assistant" && <div style={{ width: 28, height: 28, borderRadius: 999, background: "var(--brand-tint)", display: "grid", placeItems: "center", marginRight: 8, flexShrink: 0, alignSelf: "flex-start", marginTop: 2 }}><Mark size={19} chip={false} /></div>}
            <div style={{ maxWidth: "82%" }}>
              <div style={{ padding: "11px 14px", borderRadius: 18, borderTopLeftRadius: m.role === "assistant" ? 5 : 18, borderTopRightRadius: m.role === "user" ? 5 : 18, background: m.role === "user" ? "var(--brand)" : "var(--surface)", color: m.role === "user" ? "#fff" : "var(--ink)", border: m.role === "assistant" ? "1px solid var(--line)" : "none", fontSize: 14, lineHeight: 1.45, whiteSpace: "pre-wrap" }}>
                {m.text}
              </div>
              {m.charts?.map((c, j) => (
                <div key={j} className="card" style={{ padding: 12, borderRadius: 16, marginTop: 8 }}><ChartBlock chart={c} theme={theme} /></div>
              ))}
            </div>
          </div>
        ))}
        {busy && (
          <div style={{ display: "flex", alignItems: "center", marginBottom: 12 }}>
            <div style={{ width: 28, height: 28, borderRadius: 999, background: "var(--brand-tint)", display: "grid", placeItems: "center", marginRight: 8 }}><Mark size={19} chip={false} /></div>
            <div style={{ padding: "12px 16px", borderRadius: 18, borderTopLeftRadius: 5, background: "var(--surface)", border: "1px solid var(--line)" }}>
              <span className="dot" /><span className="dot" /><span className="dot" />
            </div>
          </div>
        )}
      </div>

      {messages.length <= 1 && (
        <div style={{ display: "flex", gap: 8, overflowX: "auto", padding: "0 16px 8px" }}>
          {chips.map((c) => (
            <button key={c} className="press pill" onClick={() => send(c)} style={{ whiteSpace: "nowrap", padding: "9px 14px", fontSize: 12.5, fontWeight: 500, border: "1px solid var(--line)", background: "var(--surface)", color: "var(--ink2)" }}>{c}</button>
          ))}
        </div>
      )}

      <div style={{ padding: "8px 16px 14px", display: "flex", gap: 8, alignItems: "flex-end" }}>
        <div style={{ flex: 1, display: "flex", alignItems: "center", background: "var(--surface)", border: "1px solid var(--line)", borderRadius: 22, padding: "6px 6px 6px 16px" }}>
          <input value={input} onChange={(e) => setInput(e.target.value)} onKeyDown={(e) => e.key === "Enter" && send()} placeholder="Pergunte ao Vintém…" style={{ border: "none", background: "none", outline: "none", flex: 1, fontSize: 14 }} />
          <button className="press" onClick={() => send()} disabled={busy} style={{ width: 36, height: 36, borderRadius: 999, background: input.trim() ? "var(--brand)" : "var(--surface2)", display: "grid", placeItems: "center", flexShrink: 0 }} aria-label="Enviar">
            {busy ? <Loader2 size={17} color="var(--ink2)" className="spin" /> : <Send size={16} color={input.trim() ? "#fff" : "var(--ink3)"} />}
          </button>
        </div>
      </div>
    </div>
  );
}

/* ---------- PERFIL ---------- */
function Perfil({ fin, theme, setTheme, openSheet }) {
  const [shared, setShared] = useState(false);
  const rows = [
    { icon: Repeat, label: "Assinaturas", value: `${fin.subscriptions.length} ativas`, key: "subs" },
    { icon: TrendingUp, label: "Patrimônio líquido", value: fmtShort(fin.netWorth), key: "networth" },
    { icon: Wallet, label: "Previsão de fluxo", value: "30 / 60 / 90 dias", key: "forecast" },
    { icon: Target, label: "Metas de economia", value: "2 em andamento", key: "goals" },
    { icon: Receipt, label: "Radar de impostos", value: "3 dedutíveis", key: "tax" },
  ];
  return (
    <div style={{ padding: "10px 16px 24px" }}>
      <div className="card" style={{ padding: 18, borderRadius: 20, marginBottom: 16, display: "flex", alignItems: "center", gap: 14 }}>
        <div style={{ width: 54, height: 54, borderRadius: 999, background: "linear-gradient(135deg,var(--brand),var(--lilac))", display: "grid", placeItems: "center", color: "#fff", fontWeight: 700, fontSize: 20 }} className="disp">M</div>
        <div style={{ flex: 1 }}>
          <div className="disp" style={{ fontSize: 18, fontWeight: 700 }}>Marina Costa</div>
          <div style={{ fontSize: 13, color: "var(--ink2)" }}>3 contas conectadas via Open Finance</div>
        </div>
      </div>

      {/* contas conectadas */}
      <Eyebrow>Contas conectadas</Eyebrow>
      <div className="card" style={{ borderRadius: 16, marginTop: 8, marginBottom: 16, overflow: "hidden" }}>
        {ACCOUNTS.map((a, i) => (
          <div key={a.name} style={{ display: "flex", alignItems: "center", gap: 12, padding: "13px 15px", borderTop: i ? "1px solid var(--line)" : "none" }}>
            <div style={{ width: 34, height: 34, borderRadius: 9, background: a.brand, display: "grid", placeItems: "center" }}><Landmark size={17} color="#fff" /></div>
            <div style={{ flex: 1 }}><div style={{ fontSize: 14, fontWeight: 600 }}>{a.name}</div><div style={{ fontSize: 12, color: "var(--ink2)" }}>{a.type}</div></div>
            <Money v={a.balance} size={13.5} weight={600} color="var(--ink)" />
          </div>
        ))}
      </div>

      {/* recursos */}
      <div className="card" style={{ borderRadius: 16, marginBottom: 16, overflow: "hidden" }}>
        {rows.map((r, i) => (
          <button key={r.key} className="press" onClick={() => openSheet(r.key)} style={{ width: "100%", display: "flex", alignItems: "center", gap: 12, padding: "14px 15px", borderTop: i ? "1px solid var(--line)" : "none", textAlign: "left" }}>
            <div style={{ width: 32, height: 32, borderRadius: 9, background: "var(--surface2)", display: "grid", placeItems: "center" }}><r.icon size={17} color="var(--brand)" /></div>
            <div style={{ flex: 1, fontSize: 14.5, fontWeight: 600 }}>{r.label}</div>
            <span style={{ fontSize: 12.5, color: "var(--ink2)" }}>{r.value}</span>
            <ChevronRight size={17} color="var(--ink3)" />
          </button>
        ))}
      </div>

      {/* modo compartilhado */}
      <button onClick={() => setShared((v) => !v)} className="press card" style={{ width: "100%", display: "flex", alignItems: "center", gap: 12, padding: "14px 15px", borderRadius: 16, marginBottom: 12, textAlign: "left" }}>
        <div style={{ width: 32, height: 32, borderRadius: 9, background: "var(--petal-tint)", display: "grid", placeItems: "center" }}><Users size={17} color="var(--petal)" /></div>
        <div style={{ flex: 1 }}><div style={{ fontSize: 14.5, fontWeight: 600 }}>Modo compartilhado</div><div style={{ fontSize: 12, color: "var(--ink2)" }}>{shared ? "Ativo · privacidade por categoria" : "Contas de casal ou família"}</div></div>
        <div style={{ width: 44, height: 26, borderRadius: 999, background: shared ? "var(--brand)" : "var(--surface2)", padding: 3, transition: "background .2s" }}>
          <div style={{ width: 20, height: 20, borderRadius: 999, background: "#fff", transform: shared ? "translateX(18px)" : "none", transition: "transform .2s" }} />
        </div>
      </button>
      {shared && (
        <div className="card slideup" style={{ padding: 14, borderRadius: 16, marginBottom: 12 }}>
          <Eyebrow>Visível para o Rafael</Eyebrow>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 7, marginTop: 8 }}>
            {["Mercado", "Moradia", "Transporte", "Lazer"].map((c) => <span key={c} className="pill" style={{ padding: "6px 11px", fontSize: 12, background: "var(--brand-tint)", color: "var(--brand-ink)", fontWeight: 600 }}>{c}</span>)}
            <span className="pill" style={{ padding: "6px 11px", fontSize: 12, background: "var(--surface2)", color: "var(--ink3)", fontWeight: 600 }}>Saúde · oculto</span>
          </div>
        </div>
      )}

      {/* tema */}
      <div className="card" style={{ padding: "6px", borderRadius: 16, display: "flex", marginBottom: 16 }}>
        {[["light", "Claro", Sun], ["dark", "Escuro", Moon]].map(([k, lbl, I]) => (
          <button key={k} className="press pill" onClick={() => setTheme(k)} style={{ flex: 1, display: "flex", alignItems: "center", justifyContent: "center", gap: 7, padding: "11px", fontSize: 14, fontWeight: 600, background: theme === k ? "var(--surface2)" : "transparent", color: theme === k ? "var(--ink)" : "var(--ink2)" }}><I size={16} />{lbl}</button>
        ))}
      </div>

      <div style={{ display: "flex", alignItems: "center", justifyContent: "center", gap: 7, padding: "10px", fontSize: 12, color: "var(--ink3)" }}>
        <ShieldCheck size={14} color="var(--brand)" /> Dados criptografados · LGPD by design
      </div>
    </div>
  );
}

/* ---------- SHEETS (net worth, forecast, subs, goals, tax) ---------- */
function NetWorthSheet({ fin }) {
  const assets = [...ACCOUNTS, ASSET_CAR].map((a) => ({ name: a.name, value: a.balance ?? a.value }));
  const liabs = [...LIABILITIES, { name: "Fatura cartão (aberta)", value: fin.cardInvoice }];
  const data = [{ name: "Mai", value: 98000 }, { name: "Jun", value: 101200 }, { name: "Jul", value: Math.round(fin.netWorth) }];
  return (
    <>
      <div className="card" style={{ padding: 18, borderRadius: 18, marginBottom: 16, textAlign: "center" }}>
        <Eyebrow>Ativos − Passivos</Eyebrow>
        <div className="disp num" style={{ fontSize: 34, fontWeight: 800, margin: "4px 0" }}>{fmt(fin.netWorth)}</div>
        <div style={{ fontSize: 12, color: "var(--pos)" }}>+{fmt(fin.netWorth - 101200)} desde junho</div>
        <div style={{ height: 120, marginTop: 10 }}>
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={data} margin={{ left: -20, right: 6, top: 8 }}>
              <defs><linearGradient id="nw" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="var(--brand)" stopOpacity={.3} /><stop offset="100%" stopColor="var(--brand)" stopOpacity={0} /></linearGradient></defs>
              <XAxis dataKey="name" tick={{ fontSize: 10, fill: "var(--ink3)" }} />
              <YAxis tick={{ fontSize: 10, fill: "var(--ink3)" }} tickFormatter={fmtShort} />
              <Tooltip content={<TT unit="R$" />} />
              <Area type="monotone" dataKey="value" stroke="var(--brand)" strokeWidth={2.5} fill="url(#nw)" />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </div>
      <Eyebrow color="var(--pos)">Ativos</Eyebrow>
      <div className="card" style={{ borderRadius: 14, margin: "8px 0 16px", overflow: "hidden" }}>
        {assets.map((a, i) => <div key={a.name} style={{ display: "flex", justifyContent: "space-between", padding: "12px 15px", borderTop: i ? "1px solid var(--line)" : "none", fontSize: 14 }}><span>{a.name}</span><Money v={a.value} size={13.5} color="var(--pos)" /></div>)}
      </div>
      <Eyebrow color="var(--neg)">Passivos</Eyebrow>
      <div className="card" style={{ borderRadius: 14, marginTop: 8, overflow: "hidden" }}>
        {liabs.map((a, i) => <div key={a.name} style={{ display: "flex", justifyContent: "space-between", padding: "12px 15px", borderTop: i ? "1px solid var(--line)" : "none", fontSize: 14 }}><span>{a.name}</span><Money v={-a.value} size={13.5} color="var(--neg)" /></div>)}
      </div>
    </>
  );
}

function ForecastSheet({ fin }) {
  const [days, setDays] = useState(30);
  const f = fin.forecast(days);
  return (
    <>
      <div style={{ display: "flex", gap: 8, marginBottom: 14 }}>
        {[30, 60, 90].map((d) => <button key={d} className="press pill" onClick={() => setDays(d)} style={{ flex: 1, padding: "10px", fontSize: 13.5, fontWeight: 600, background: days === d ? "var(--brand)" : "var(--surface2)", color: days === d ? "#fff" : "var(--ink2)" }}>{d} dias</button>)}
      </div>
      <div className="card" style={{ padding: 16, borderRadius: 18, marginBottom: 14 }}>
        <div style={{ height: 180 }}>
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={f.pts} margin={{ left: -14, right: 8, top: 8 }}>
              <defs><linearGradient id="fc" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor={f.risk ? "var(--neg)" : "var(--brand)"} stopOpacity={.28} /><stop offset="100%" stopColor={f.risk ? "var(--neg)" : "var(--brand)"} stopOpacity={0} /></linearGradient></defs>
              <CartesianGrid strokeDasharray="3 3" stroke="var(--line)" vertical={false} />
              <XAxis dataKey="label" tick={{ fontSize: 9, fill: "var(--ink3)" }} interval={Math.ceil(f.pts.length / 5)} />
              <YAxis tick={{ fontSize: 10, fill: "var(--ink3)" }} tickFormatter={fmtShort} />
              <Tooltip content={<TT unit="R$" />} />
              <ReferenceLine y={0} stroke="var(--neg)" strokeDasharray="4 4" />
              <Area type="monotone" dataKey="bal" stroke={f.risk ? "var(--neg)" : "var(--brand)"} strokeWidth={2.5} fill="url(#fc)" />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </div>
      <div className="card" style={{ padding: 14, borderRadius: 16, display: "flex", gap: 12, alignItems: "center", background: f.risk ? "var(--petal-tint)" : "var(--brand-tint)", border: "none" }}>
        {f.risk ? <AlertTriangle size={22} color="var(--neg)" /> : <Check size={22} color="var(--brand)" />}
        <div style={{ fontSize: 13, color: f.risk ? "var(--neg)" : "var(--brand-ink)" }}>
          {f.risk ? <>Risco: seu saldo pode chegar a <b className="num">{fmt(f.min)}</b> em {f.minLabel}. Considere adiar gastos variáveis.</> : <>Tudo certo. Menor saldo previsto: <b className="num">{fmt(f.min)}</b> em {f.minLabel}.</>}
        </div>
      </div>
    </>
  );
}

function SubsSheet({ fin }) {
  const total = fin.subscriptions.reduce((a, s) => a + s.monthly, 0);
  return (
    <>
      <div className="card" style={{ padding: 16, borderRadius: 18, marginBottom: 14, display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <div><Eyebrow>Total mensal</Eyebrow><Money v={-total} size={24} weight={800} color="var(--ink)" /></div>
        <div style={{ textAlign: "right" }}><div style={{ fontSize: 12, color: "var(--ink2)" }}>Por ano</div><span className="num" style={{ fontSize: 15, fontWeight: 700 }}>{fmt(total * 12)}</span></div>
      </div>
      {fin.subscriptions.map((s) => (
        <div key={s.desc} className="card" style={{ padding: "13px 15px", borderRadius: 14, marginBottom: 10, display: "flex", alignItems: "center", gap: 12 }}>
          <div style={{ width: 36, height: 36, borderRadius: 10, background: `color-mix(in srgb, ${catColor(s.category)} 14%, transparent)`, display: "grid", placeItems: "center" }}><CatIcon c={s.category} size={18} /></div>
          <div style={{ flex: 1 }}>
            <div style={{ fontSize: 14.5, fontWeight: 600, display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
              {s.desc}
              {s.increased && <span className="pill" style={{ fontSize: 10, fontWeight: 700, padding: "2px 7px", background: "var(--petal-tint)", color: "var(--petal)" }}>↑ subiu</span>}
              {s.lowUse && <span className="pill" style={{ fontSize: 10, fontWeight: 700, padding: "2px 7px", background: "var(--surface2)", color: "var(--ink2)" }}>pouco usada</span>}
            </div>
            <div style={{ fontSize: 12, color: "var(--ink2)" }}>{s.increased ? `Era ${fmt(s.prevPrice)} · agora ` : "Cobrança mensal · "}<Money v={-s.monthly} size={12} color="var(--ink2)" /></div>
          </div>
          {s.lowUse && <button className="press pill" style={{ padding: "7px 12px", fontSize: 12, fontWeight: 600, border: "1px solid var(--line)", color: "var(--neg)", display: "flex", gap: 5, alignItems: "center" }}><Scissors size={13} /> Cancelar</button>}
        </div>
      ))}
    </>
  );
}

function GoalsSheet({ goals }) {
  const [celebrate, setCelebrate] = useState(null);
  return (
    <>
      {goals.map((g) => {
        const pct = g.saved / g.target;
        return (
          <div key={g.name} className="card" style={{ padding: 16, borderRadius: 18, marginBottom: 12 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
              <Ring pct={pct} size={64} stroke={8} color={g.color}><span style={{ fontSize: 24 }} className={celebrate === g.name ? "pop" : ""}>{g.emoji}</span></Ring>
              <div style={{ flex: 1 }}>
                <div className="disp" style={{ fontSize: 16, fontWeight: 700 }}>{g.name}</div>
                <div className="num" style={{ fontSize: 13, color: "var(--ink2)", marginTop: 2 }}>{fmt(g.saved)} de {fmt(g.target)}</div>
                <div style={{ fontSize: 12, color: g.color, fontWeight: 600, marginTop: 3 }}>{Math.round(pct * 100)}% · faltam {fmt(g.target - g.saved)}</div>
              </div>
            </div>
            <div style={{ display: "flex", gap: 8, marginTop: 12 }}>
              <button className="press pill" onClick={() => { setCelebrate(g.name); setTimeout(() => setCelebrate(null), 900); }} style={{ flex: 1, padding: "10px", fontSize: 13, fontWeight: 600, background: g.color, color: "#fff" }}>Guardar R$ 200</button>
              <button className="press pill" style={{ padding: "10px 14px", fontSize: 13, fontWeight: 600, background: "var(--surface2)", color: "var(--ink2)" }}>Editar</button>
            </div>
          </div>
        );
      })}
      <button className="press" style={{ width: "100%", padding: 15, borderRadius: 16, border: "1.5px dashed var(--line)", color: "var(--brand)", fontWeight: 600, fontSize: 14, display: "flex", alignItems: "center", justifyContent: "center", gap: 6 }}><Plus size={17} /> Nova meta</button>
    </>
  );
}

function TaxSheet({ fin }) {
  const deductible = fin.txns.filter((t) => t.date >= "2026-07-01" && (t.category === "Saúde" || t.category === "Educação") && t.amount < 0).slice(0, 6);
  const total = -deductible.reduce((a, t) => a + t.amount, 0);
  return (
    <>
      <div className="card" style={{ padding: 16, borderRadius: 18, marginBottom: 14, background: "var(--brand-tint)", border: "none" }}>
        <Eyebrow color="var(--brand-ink)">Dedutível em julho</Eyebrow>
        <Money v={total} size={24} weight={800} color="var(--brand-ink)" />
        <div style={{ fontSize: 12.5, color: "var(--brand-ink)", marginTop: 4 }}>Marcamos automaticamente gastos de saúde e educação. Anexe os recibos para a declaração.</div>
      </div>
      {deductible.map((t) => (
        <div key={t.id} className="card" style={{ padding: "12px 15px", borderRadius: 14, marginBottom: 10, display: "flex", alignItems: "center", gap: 12 }}>
          <div style={{ width: 34, height: 34, borderRadius: 10, background: `color-mix(in srgb, ${catColor(t.category)} 14%, transparent)`, display: "grid", placeItems: "center" }}><CatIcon c={t.category} size={17} /></div>
          <div style={{ flex: 1 }}><div style={{ fontSize: 14, fontWeight: 600 }}>{t.desc}</div><div style={{ fontSize: 12, color: "var(--ink2)" }}>{t.category} · {new Date(t.date + "T12:00").toLocaleDateString("pt-BR")}</div></div>
          <Money v={t.amount} size={13.5} />
          <button className="press" style={{ width: 32, height: 32, borderRadius: 9, background: "var(--surface2)", display: "grid", placeItems: "center" }} aria-label="Anexar recibo"><Camera size={16} color="var(--brand)" /></button>
        </div>
      ))}
    </>
  );
}

/* ============================================================================
   LOGO — marca do vintém (moeda)
   ========================================================================== */
function Mark({ size = 64, chip = true }) {
  const s = size;
  const uid = "v" + size + (chip ? "c" : "");
  return (
    <svg width={s} height={s} viewBox="0 0 128 128" style={{ display: "block" }}>
      <defs>
        <linearGradient id={uid + "g"} x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#00E676" /><stop offset="1" stopColor="#00BFA5" /></linearGradient>
        <linearGradient id={uid + "t"} x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#00BFA5" /><stop offset="1" stopColor="#0A8F7E" /></linearGradient>
      </defs>
      {chip && <rect x="4" y="4" width="120" height="120" rx="30" fill="#0D1117" />}
      <path d="M30,24 L61,92" stroke={`url(#${uid}t)`} strokeWidth="22" strokeLinecap="round" fill="none" />
      <path d="M61,92 L102,16" stroke={`url(#${uid}g)`} strokeWidth="22" strokeLinecap="round" fill="none" />
    </svg>
  );
}

/* ============================================================================
   ONBOARDING
   ========================================================================== */
function Onboarding({ onConnect }) {
  const [loading, setLoading] = useState(false);
  const banks = [["Nubank", "#820AD1"], ["Itaú", "#EC7000"], ["Bradesco", "#CC092F"], ["Inter", "#FF7A00"], ["C6", "#242424"], ["BB", "#FDE500"]];
  return (
    <div style={{ height: "100%", display: "flex", flexDirection: "column", padding: "0 24px", background: "var(--bg)" }}>
      <div style={{ flex: 1, display: "flex", flexDirection: "column", justifyContent: "center", alignItems: "center", textAlign: "center" }}>
        <div className="pop" style={{ borderRadius: 26, marginBottom: 20, boxShadow: "var(--shadow-lg)" }}>
          <Mark size={82} />
        </div>
        <div className="disp" style={{ fontSize: 38, fontWeight: 800, letterSpacing: "-.02em" }}>VINTÉM<span style={{ color: "var(--brand)", fontSize: 22, fontWeight: 600 }}>.ai</span></div>
        <div style={{ fontSize: 15, color: "var(--brand)", fontWeight: 600, marginTop: 2 }}>Seu dinheiro. Sua visão. Suas decisões.</div>
        <div style={{ fontSize: 14.5, color: "var(--ink2)", marginTop: 10, maxWidth: 290, lineHeight: 1.45 }}>Todas as suas contas, cartões e investimentos num lugar só — com uma IA que te ajuda a decidir.</div>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 10, justifyContent: "center", marginTop: 28, maxWidth: 260 }}>
          {banks.map(([b, c]) => (
            <div key={b} className="fadein" style={{ width: 46, height: 46, borderRadius: 14, background: "var(--surface)", border: "1px solid var(--line)", display: "grid", placeItems: "center", boxShadow: "var(--shadow)" }}>
              <span style={{ width: 22, height: 22, borderRadius: 7, background: c }} />
            </div>
          ))}
        </div>
      </div>
      <div style={{ paddingBottom: 34 }}>
        <Btn onClick={() => { setLoading(true); setTimeout(onConnect, 1400); }} disabled={loading}>
          {loading ? <><Loader2 size={18} className="spin" /> Conectando com segurança…</> : <>Conectar via Open Finance</>}
        </Btn>
        <div style={{ textAlign: "center", fontSize: 11.5, color: "var(--ink3)", marginTop: 12, display: "flex", alignItems: "center", justifyContent: "center", gap: 5 }}>
          <ShieldCheck size={13} /> Conexão simulada · dados de exemplo · nada sai do dispositivo
        </div>
      </div>
    </div>
  );
}

/* ============================================================================
   APP
   ========================================================================== */
function TabBtn({ t, tab, setTab }) {
  const active = tab === t.key; const I = t.icon;
  return (
    <button className="press" onClick={() => setTab(t.key)} aria-label={t.key} aria-current={active} style={{ flex: 1, display: "flex", flexDirection: "column", alignItems: "center", gap: 3, padding: "6px 0" }}>
      <div style={{ padding: "5px 14px", borderRadius: 999, background: active ? "var(--brand-tint)" : "transparent", transition: "background .2s" }}>
        <I size={21} color={active ? "var(--brand)" : "var(--ink3)"} strokeWidth={active ? 2.5 : 2} />
      </div>
      <span style={{ fontSize: 10, fontWeight: active ? 700 : 500, color: active ? "var(--brand)" : "var(--ink3)" }}>{t.key}</span>
    </button>
  );
}
const TABS = [

  { key: "Início", icon: HomeIcon },
  { key: "Transações", icon: ArrowLeftRight },
  { key: "Orçamento", icon: Wallet },
  { key: "Assistente", icon: Sparkles },
  { key: "Perfil", icon: User },
];
const TAB_TITLE = { "Início": "Início", "Transações": "Transações", "Orçamento": "Orçamento", "Assistente": "Vintém", "Perfil": "Perfil" };

export default function App() {
  const [theme, setTheme] = useState("dark");
  const [connected, setConnected] = useState(false);
  const [tab, setTab] = useState("Início");
  const [sheet, setSheet] = useState(null);
  const [toastMsg, setToastMsg] = useState(null);
  const fin = useFinance();

  const goals = useMemo(() => ([
    { name: "Viagem pro Chile", emoji: "✈️", saved: 3200, target: 5000, color: "#3E7CA8", monthly: 500 },
    { name: "Reserva de emergência", emoji: "🛟", saved: 11800, target: 18000, color: "#16624A", monthly: 800 },
  ]), []);

  useEffect(() => {
    const el = document.getElementById("vintem-style");
    if (!el) { const s = document.createElement("style"); s.id = "vintem-style"; s.textContent = GLOBAL_CSS + ".spin{animation:spin 1s linear infinite}@keyframes spin{to{transform:rotate(360deg)}}"; document.head.appendChild(s); }
  }, []);

  const toast = (m) => { setToastMsg(m); setTimeout(() => setToastMsg(null), 3200); };
  const openSheet = (k) => setSheet(k);

  const sheetTitle = { networth: "Patrimônio líquido", forecast: "Previsão de fluxo de caixa", subs: "Assinaturas", goals: "Metas de economia", tax: "Radar de impostos" };

  return (
    <div style={{ minHeight: "100vh", background: theme === "dark" ? "#05070A" : "#E2E8E4", display: "grid", placeItems: "center", padding: "16px 0" }}>
      <div className="vintem" data-theme={theme} style={{ width: "100%", maxWidth: 428, height: "min(920px, 96vh)", background: "var(--bg)", borderRadius: 34, overflow: "hidden", position: "relative", display: "flex", flexDirection: "column", boxShadow: "0 30px 80px rgba(0,0,0,.35)", border: theme === "dark" ? "1px solid #2A313B" : "1px solid #D4DCD6" }}>

        {!connected ? (
          <Onboarding onConnect={() => setConnected(true)} />
        ) : (
          <>
            {/* topbar */}
            <div style={{ padding: "16px 18px 8px", display: "flex", alignItems: "center", justifyContent: "space-between", background: "var(--bg)" }}>
              <div>
                {tab === "Início" && <div style={{ fontSize: 12.5, color: "var(--ink2)" }}>Bom dia, Marina 👋</div>}
                <div className="disp" style={{ fontSize: 25, fontWeight: 800, letterSpacing: "-.02em" }}>{TAB_TITLE[tab]}</div>
              </div>
              <div style={{ display: "flex", gap: 8 }}>
                <button className="press" onClick={() => setTheme((t) => t === "light" ? "dark" : "light")} style={{ width: 38, height: 38, borderRadius: 999, background: "var(--surface)", border: "1px solid var(--line)", display: "grid", placeItems: "center" }} aria-label="Alternar tema">{theme === "light" ? <Moon size={17} /> : <Sun size={17} />}</button>
                <button className="press" style={{ width: 38, height: 38, borderRadius: 999, background: "var(--surface)", border: "1px solid var(--line)", display: "grid", placeItems: "center", position: "relative" }} aria-label="Notificações">
                  <Bell size={17} /><span style={{ position: "absolute", top: 9, right: 10, width: 7, height: 7, borderRadius: 999, background: "var(--petal)" }} />
                </button>
              </div>
            </div>

            {/* conteúdo */}
            <div key={tab} className="fadein" style={{ flex: 1, overflowY: tab === "Assistente" ? "hidden" : "auto", display: "flex", flexDirection: "column" }}>
              {tab === "Início" && <Home fin={fin} goals={goals} go={setTab} openSheet={openSheet} theme={theme} />}
              {tab === "Transações" && <Transacoes fin={fin} toast={toast} />}
              {tab === "Orçamento" && <Orcamento fin={fin} toast={toast} />}
              {tab === "Assistente" && <Assistente fin={fin} goals={goals} theme={theme} />}
              {tab === "Perfil" && <Perfil fin={fin} theme={theme} setTheme={setTheme} openSheet={openSheet} />}
            </div>

            {/* bottom tabs + FAB */}
            <div style={{ display: "flex", alignItems: "center", padding: "6px 10px calc(6px + env(safe-area-inset-bottom))", background: "var(--surface)", borderTop: "1px solid var(--line)" }}>
              <TabBtn t={{ key: "Início", icon: HomeIcon }} tab={tab} setTab={setTab} />
              <TabBtn t={{ key: "Transações", icon: ArrowLeftRight }} tab={tab} setTab={setTab} />
              <button className="press" onClick={() => setTab("Assistente")} aria-label="Assistente" style={{ flexShrink: 0, margin: "0 4px", transform: "translateY(-16px)" }}>
                <div style={{ width: 56, height: 56, borderRadius: 999, background: "linear-gradient(150deg,#00E676,#00BFA5)", display: "grid", placeItems: "center", boxShadow: "0 10px 26px rgba(0,230,118,.45)" }}>
                  <Sparkles size={24} color="#062015" fill="#062015" />
                </div>
              </button>
              <TabBtn t={{ key: "Orçamento", icon: Wallet }} tab={tab} setTab={setTab} />
              <TabBtn t={{ key: "Perfil", icon: User }} tab={tab} setTab={setTab} />
            </div>

            <Toast msg={toastMsg} />
            <Sheet open={!!sheet} onClose={() => setSheet(null)} title={sheetTitle[sheet]}>
              {sheet === "networth" && <NetWorthSheet fin={fin} />}
              {sheet === "forecast" && <ForecastSheet fin={fin} />}
              {sheet === "subs" && <SubsSheet fin={fin} />}
              {sheet === "goals" && <GoalsSheet goals={goals} />}
              {sheet === "tax" && <TaxSheet fin={fin} />}
            </Sheet>
          </>
        )}
      </div>
    </div>
  );
}
