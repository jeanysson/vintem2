# AQHF — Autonomous Quant Hedge Fund · Arquitetura e Planejamento Técnico

> Documento vivo. Cada seção indica o **status real de implementação** (✅ implementado e testado,
> 🟡 parcial, ⏳ planejado). Nada aqui descreve resultados de backtest: resultados só existem quando
> gerados pelo motor de backtest sobre dados reais baixados pelo operador.

---

## 1. Arquitetura geral

```
                         ┌───────────────────────────────────────────────┐
                         │              DASHBOARD (React/Vite)            │ ⏳ Etapa 5
                         │  Principal · Operações · IA · Estratégias · Risco│
                         └───────────────▲───────────────────────────────┘
                                         │ REST + WebSocket (somente leitura + kill switch)
┌────────────────────────────────────────┴─────────────────────────────────────────┐
│                          API GATEWAY  (FastAPI · asyncio)                          │ 🟡
└──────▲──────────────▲───────────────▲───────────────▲───────────────▲─────────────┘
       │              │               │               │               │
┌──────┴─────┐ ┌──────┴──────┐ ┌──────┴──────┐ ┌──────┴──────┐ ┌──────┴──────────┐
│ MARKET DATA│ │  SCANNER    │ │  STRATEGY   │ │ RISK ENGINE │ │ EXECUTION ENGINE│
│ REST + WS  │→│ universo +  │→│  ENGINES    │→│ (autoridade │→│ ordens, idempot.│
│ klines,    │ │ filtros +   │ │ A Trend     │ │  superior)  │ │ reconciliação   │
│ book, OI,  │ │ score       │ │ B MeanRev   │ │ sizing,     │ │ Paper / Testnet │
│ funding,LSR│ │             │ │ C Breakout  │ │ limites,    │ │ / Real          │
└────────────┘ └─────────────┘ │      ↓      │ │ breakers,   │ └───────┬─────────┘
       ▲                       │ D AI MASTER │ │ portfólio   │         │
       │                       │ + REGIME    │ └─────────────┘         ▼
       │                       └─────────────┘                 ┌──────────────┐
       │                                                       │ BINANCE USDT-M│
┌──────┴────────────────────────────────────────────┐          │   FUTURES     │
│ RESEARCH LAB (processo isolado, sem acesso à exec.)│          └──────────────┘
│ backtest · walk-forward · CV purgada · robustez ·   │
│ sensibilidade · registry Champion/Challenger       │
└────────────────────────────────────────────────────┘
┌────────────────────────────────────────────────────┐
│ PERSISTÊNCIA: PostgreSQL (fonte de auditoria)      │
│ Redis (cache de mercado, pub/sub, locks)           │
└────────────────────────────────────────────────────┘
```

Princípios:

1. **Separação de autoridade.** O Risk Engine é código determinístico, sem ML, e recebe
   seus limites de um arquivo de configuração imutável em runtime (`RiskLimits` é `frozen`).
   Nenhum módulo de IA possui referência mutável a ele.
2. **A exchange é a fonte da verdade.** O estado local é cache; na inicialização e
   periodicamente o sistema reconcilia posições/ordens com a Binance.
3. **Causalidade.** Todo indicador é calculado apenas com dados até o candle fechado `t`.
   Decisões tomadas em `t` executam no `open` de `t+1` (backtest) ou no próximo tick (live).
4. **Mesmo código em todos os modos.** Estratégias, Master e Risk são idênticos em
   Backtest/Paper/Testnet/Real; muda apenas o `Broker` (simulado, paper, testnet, real).
5. **Não operar é uma decisão válida** e é registrada com sua justificativa.

## 2. Desenho dos módulos (pacote `aqhf`)

| Módulo | Responsabilidade | Status |
|---|---|---|
| `aqhf.config` | `RiskLimits` (frozen, validado nas faixas permitidas), `Settings` (modo, credenciais via env) | ✅ |
| `aqhf.core.types` | Tipos de domínio: `Signal`, `Decision`, `OrderIntent`, `Position`, `Fill`, enums | ✅ |
| `aqhf.indicators` | RSI, MACD, Bollinger, EMA/SMA, VWAP, ATR, ADX/DI, Donchian, z-score, divergências, pivôs S/R, compressão BB, volume relativo, correlação | ✅ |
| `aqhf.regime` | Classificação de regime (tendência/lateral, vol alta/baixa, anormal) | ✅ |
| `aqhf.strategies.trend` | Motor A — Trend Following & Momentum | ✅ |
| `aqhf.strategies.mean_reversion` | Motor B — Mean Reversion | ✅ |
| `aqhf.strategies.breakout` | Motor C — Volatility & Breakout | ✅ |
| `aqhf.mtf` | Reamostragem 5m→15m/1h/4h/1d sem look-ahead e score de confluência | ✅ |
| `aqhf.master` | Motor D — AI Master: ponderação por regime e desempenho, conflito, custos, veto | ✅ |
| `aqhf.risk` | Sizing, limites, exposição, correlação, circuit breakers, kill switch | ✅ |
| `aqhf.portfolio` | Visão consolidada, exposição direcional/por cluster, stress | ✅ (em `risk`) |
| `aqhf.backtest` | Simulador bar-a-bar com taxas, slippage, funding, parciais, trailing, break-even | ✅ |
| `aqhf.research` | Métricas, walk-forward, CV purgada, sensibilidade, Monte Carlo, Deflated Sharpe, registry | ✅ |
| `aqhf.exchange.binance` | Cliente REST USDT-M assinado (HMAC), rate-limit, filtros/precisão, clientOrderId | ✅ |
| `aqhf.exchange.paper` | Broker de paper trading (book real, sem enviar ordens) | ✅ |
| `aqhf.exchange.ws` | Streams WebSocket (kline, markPrice, bookTicker, userData) | ⏳ Etapa 3 |
| `aqhf.scanner` | Universo elegível, filtros de liquidez/spread, score de oportunidade | ✅ |
| `aqhf.execution` | Gerenciador de posição (parciais, trailing, BE), reconciliação | 🟡 lógica pura ✅; loop live ⏳ |
| `aqhf.storage` | SQLAlchemy (PostgreSQL em produção, SQLite em testes), journal de auditoria | ✅ |
| `aqhf.api` | FastAPI: estado, métricas, kill switch | 🟡 |
| `aqhf.reports` | Relatórios diário/semanal/mensal | ⏳ Etapa 6 |
| `dashboard/` | React + Recharts | ⏳ Etapa 5 |

## 3. Fluxo de decisão

```
a cada candle fechado (5m) para cada símbolo do universo ranqueado:
  1. Dados válidos?  (gap, timestamp atrasado, preço ≤0, spread anormal) ── não → breaker DATA
  2. Regime ← RegimeDetector(1h/4h)              (sem dados suficientes → UNKNOWN → não opera)
  3. Sinais ← [Trend, MeanRev, Breakout].evaluate(frames multi-timeframe)
        cada Signal = {direção, força∈[0,1], entrada, stop, alvos, timeframes, motivos}
  4. Master:
        a. descarta sinais com R:R líquido de custos < mínimo
        b. peso(estratégia) = afinidade_regime × desempenho_bayesiano(estratégia, regime)
        c. conflitos LONG×SHORT no mesmo ativo: se |score_long − score_short| < margem → NÃO OPERA
        d. escolhe o melhor sinal; score final = força × peso × confluência_MTF × liquidez
        e. score < limiar → NÃO OPERA (motivo registrado)
  5. Risk Engine (veto absoluto):
        breakers ativos? kill switch? perda diária / DD? nº posições? exposição? correlação?
        sizing = (equity × risco%) / (distância_stop + custos) → limitado por margem, alavancagem
        máxima, concentração e notional mínimo/filtros do contrato
  6. Execution: OrderIntent com clientOrderId determinístico → Broker
  7. PositionManager acompanha: alvos parciais, BE, trailing ATR, invalidação, tempo máximo
  8. Journal: toda decisão (inclusive "não operar") é persistida
```

## 4. Banco de dados (PostgreSQL)

Implementado em `aqhf/storage/models.py` (SQLAlchemy 2.0). Tabelas:

| Tabela | Campos principais |
|---|---|
| `decisions` | id, ts, symbol, regime, signals_json, chosen_strategy, action(OPEN/SKIP), reason, score, risk_json |
| `orders` | client_order_id (PK, idempotência), exchange_order_id, symbol, side, type, qty, price, stop_price, reduce_only, status, mode, created_at, updated_at |
| `fills` | id, client_order_id(FK), ts, price, qty, fee, fee_asset, is_maker |
| `positions` | id, symbol, side, strategy, opened_at, closed_at, avg_entry, qty, leverage, stop, targets_json, realized_pnl, fees, funding, close_reason, meta_json |
| `position_events` | id, position_id, ts, kind (ENTRY/ADD/PARTIAL/STOP_MOVE/BE/TRAIL/CLOSE), payload_json |
| `funding_payments` | id, symbol, ts, rate, amount |
| `equity_snapshots` | ts, equity, balance, upnl, margin_used, drawdown |
| `strategies` | id, name, version, params_json, status (RESEARCH/CHALLENGER/CHAMPION/REJECTED/RETIRED), created_at |
| `strategy_evaluations` | id, strategy_id, kind (BACKTEST/WF/OOS/PAPER), period, metrics_json, data_hash, created_at |
| `risk_events` | id, ts, breaker, level, detail, resolved_at, resolved_by |
| `audit_log` | id, ts, actor (system/operator), action, detail_json |

Redis (Etapa 3): `md:{symbol}:{tf}` (candles recentes), `book:{symbol}`, canal `events`, lock `exec:{symbol}`.

## 5. Metodologia quantitativa

**Dados.** Klines oficiais da Binance (`/fapi/v1/klines`), funding (`/fapi/v1/fundingRate`),
OI e Long/Short (`/futures/data/*`, histórico limitado a ~30 dias pela própria Binance —
limitação declarada). Universo histórico deve incluir contratos deslistados quando
disponíveis em data.binance.vision para mitigar **survivorship bias**; o registry grava o
hash do dataset usado em cada avaliação.

**Anti-leakage.**
- Indicadores puramente causais (testes verificam que truncar o futuro não altera o passado).
- Reamostragem MTF usa somente candles superiores **fechados** (`label=right`, shift).
- Sinal em `close[t]` → execução em `open[t+1]` com slippage.
- Stops/alvos intrabar com convenção pessimista: se stop e alvo cabem no mesmo candle, assume stop.

**Custos.** Taxa maker/taker configurável (padrão 0,02%/0,05%), slippage proporcional
ao ATR/spread + fixo em bps, funding aplicado nos horários de funding (00/08/16 UTC) ao
notional da posição. Resultado reportado é **sempre líquido**.

**Validação (pipeline obrigatório para aprovação).**
1. Backtest in-sample (somente para otimização).
2. **Walk-forward** ancorado ou rolante: otimiza em janela de treino, avalia na seguinte;
   resultado OOS concatenado é o único considerado.
3. **CV temporal purgada com embargo** (López de Prado) para modelos de ML.
4. **Sensibilidade**: grade vizinha dos parâmetros; exige que ≥ 60% dos vizinhos sejam
   lucrativos (platô, não pico).
5. **Robustez**: Monte Carlo de reordenação/bootstrapping de trades → DD no percentil 95;
   stress de custos (2× taxas, 2× slippage).
6. **Deflated Sharpe Ratio** (Bailey & López de Prado) considerando o nº de tentativas
   registradas — penaliza busca excessiva.
7. Critérios mínimos (configuráveis): ≥ 100 trades OOS, PF OOS ≥ 1,2, DSR ≥ 0,95,
   MaxDD OOS ≤ 15%, ≥ 55% dos meses positivos, PF > 1 em pelo menos 2 regimes.

**Métricas.** Profit Factor, Sharpe, Sortino, MaxDD, Calmar, Win Rate, Expectativa,
retorno líquido, nº trades, consistência mensal, desempenho por regime.

**Champion vs Challenger.** Challenger roda em paper em paralelo. Promoção exige: critérios
acima + teste de superioridade (bootstrap da diferença de retornos diários com IC 95% > 0)
+ DD não pior que o Champion. Toda transição é gravada no registry.

**Aprendizado adaptativo (Master).** Para cada (estratégia, regime), mantém posterior
Beta(α, β) sobre a taxa de acerto e média exponencial do R-múltiplo realizado; o peso é
a expectativa posterior conservadora (quantil inferior). Isso é auditável e não altera
risco — só a preferência entre estratégias.

## 6. Modelo de gerenciamento de risco

| Parâmetro | Padrão | Faixa permitida (validada) |
|---|---|---|
| Risco por operação | 0,5% | 0,25% – 1,0% |
| Perda diária máxima | 2% | 0,5% – 5% |
| Drawdown máximo | 8% | 2% – 20% |
| Exposição bruta máx. (notional/equity) | 3,0× | 0,5 – 5 |
| Posições simultâneas | 5 | 1 – 20 |
| Concentração por ativo (risco) | 1,0% | — |
| Alavancagem máxima | 5× | 1 – 10 |
| Correlação máx. entre posições na mesma direção | 0,8 | — |
| Perdas consecutivas para pausa | 4 | — |

**Sizing:** `qty = (equity × risco%) / (|entrada − stop| + custo_estimado_por_unidade)`,
depois limitado por: margem disponível × alavancagem permitida, exposição bruta restante,
filtros `LOT_SIZE/MIN_NOTIONAL` do contrato. A alavancagem é escolhida como
`ceil(notional / (margem_alocável))`, nunca acima do máximo — ela determina margem, **não** risco
(o risco é fixado pelo stop).

**Risco de carteira:** posições na mesma direção com correlação de retornos > limiar
são contadas como um único "cluster"; o risco somado do cluster não pode exceder
o limite de concentração. Stress: choque de −10%/+10% em BTC propagado por beta.

**Circuit breakers** (estado: OK → TRIPPED → requer reset):
`DAILY_LOSS`, `DRAWDOWN` (crítico — reset humano), `CONSECUTIVE_LOSSES`, `CONNECTIVITY`,
`DATA_INTEGRITY`, `SPREAD`, `SLIPPAGE`, `VOLATILITY`, `EXECUTION_ERRORS`,
`RECONCILIATION` (crítico — reset humano). Breakers não críticos reabrem por critério
objetivo (tempo + condição normalizada). **Kill switch** bloqueia novas entradas e,
conforme política (`FLATTEN` ou `HOLD_WITH_STOPS`), encerra posições.

## 7. Integração Binance USDT-M Futures

- Base URLs: produção `https://fapi.binance.com`, testnet `https://testnet.binancefuture.com`.
- Autenticação HMAC-SHA256 em `query string`, `recvWindow`, sincronização de relógio
  via `/fapi/v1/time`.
- Rate limit: leitura dos headers `X-MBX-USED-WEIGHT-1M` e limitador token-bucket local;
  backoff em 429/418.
- `exchangeInfo`: `PRICE_FILTER.tickSize`, `LOT_SIZE.stepSize/minQty`, `MARKET_LOT_SIZE`,
  `MIN_NOTIONAL` → arredondamento com `Decimal` (nunca float).
- Ordens: `newClientOrderId` determinístico `aqhf-{hash(decision_id, leg)}` (≤36 chars) →
  reenvio após timeout não duplica (Binance rejeita duplicado; consulta por clientOrderId).
- Proteção: após fill de entrada, envia `STOP_MARKET` `reduceOnly`/`closePosition` com
  `workingType=MARK_PRICE`. Posição sem stop é tratada como incidente.
- Modo de posição: requer one-way (`dualSidePosition=false`) e margem ISOLATED
  (verificados na inicialização; o sistema não opera se divergir).
- Reconciliação: `/fapi/v2/positionRisk`, `/fapi/v1/openOrders`, `/fapi/v2/account`.
- Chaves **somente** via variáveis de ambiente; chave sem permissão de saque (o operador
  deve configurar isso na Binance — o sistema não consegue garantir, apenas documentar).
- Modo REAL exige `AQHF_MODE=real` **e** `AQHF_REAL_CONFIRM=I_ACCEPT_REAL_TRADING_RISK`.

## 8. Cronograma de desenvolvimento (etapas com validação)

| Etapa | Entrega | Critério de validação | Status |
|---|---|---|---|
| 0 | Arquitetura e planejamento | Este documento | ✅ |
| 1 | Núcleo quantitativo: indicadores, regime, 3 motores, Master, MTF | Testes unitários + teste anti-look-ahead | ✅ |
| 2 | Risk Engine + Backtester + Research Lab (WF, CV, robustez, DSR, registry) | Testes determinísticos com cenários sintéticos conhecidos | ✅ |
| 2b | Cliente Binance REST + filtros + paper broker + scanner + storage | Testes com HTTP mockado; teste real só com rede liberada | ✅ |
| 3 | Market data live (WebSocket), loop de trading async, PositionManager live, reconciliação no boot | Paper trading 24h sem erros; reinício recupera estado | ⏳ |
| 4 | Testnet: execução real de ordens, proteção, breakers de execução | Bateria de cenários na testnet | ⏳ |
| 5 | Dashboard React + WebSocket | Todos os painéis listados com dados reais do backend | ⏳ |
| 6 | Relatórios, Champion/Challenger automático, ML (classificador de regime/meta-labeling) | Pipeline completo em paper | ⏳ |
| 7 | Docker/VPS, monitoramento, backups | Operação contínua 2 semanas em testnet | ⏳ |
| 8 | Habilitação REAL (decisão do operador) | Checklist assinado pelo operador | ⏳ |

## 9. Limitações conhecidas (honestidade técnica)

- Volatilidade implícita não existe para a maioria dos perpétuos USDT-M; usamos apenas volatilidade realizada.
- Histórico de OI e Long/Short Ratio na API da Binance é limitado (~30 dias); estratégias
  que dependem deles não podem ser validadas em longo prazo.
- Book de ofertas histórico não está disponível na API; slippage de backtest é modelado, não observado.
- Neste ambiente de desenvolvimento não há acesso garantido à Binance: os testes do cliente
  usam HTTP mockado. A validação em Testnet é responsabilidade da Etapa 4.
- Nenhuma estratégia aqui tem rentabilidade comprovada. Os parâmetros padrão são pontos de
  partida razoáveis da literatura, **não** parâmetros otimizados.
