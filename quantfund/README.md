# AQHF — Autonomous Quant Hedge Fund (Binance USDT-M Futures)

Infraestrutura de negociação quantitativa com múltiplos motores de decisão, Risk Engine
independente com autoridade de veto, laboratório de pesquisa com validação anti-overfitting
e execução idêntica em Backtest / Paper / Testnet / Real.

**Arquitetura, banco de dados, metodologia, modelo de risco, integração Binance e cronograma:**
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Status (Etapas 0–2b concluídas)

| Etapa | Conteúdo | Status |
|---|---|---|
| 0 | Arquitetura e planejamento | ✅ |
| 1 | Indicadores causais, Regime Detector, Multi-Timeframe, Motores A/B/C, AI Master | ✅ |
| 2 | Risk Engine + circuit breakers, Gestor de posição, Backtester, Research Lab | ✅ |
| 2b | Cliente Binance REST, filtros, Paper broker, Reconciliação, Scanner, Storage, API | ✅ |
| 3 | WebSocket + loop de trading live em PAPER, reconciliação no boot | ⏳ próxima |
| 4 | Testnet | ⏳ |
| 5 | Dashboard React | ⏳ |
| 6 | Relatórios, Champion/Challenger automático, modelos de ML | ⏳ |
| 7 | Docker/VPS/monitoramento | ⏳ |

O sistema **ainda não opera em tempo real**: as etapas 3+ ligam os módulos prontos ao fluxo de dados ao vivo.

## Instalação e testes

```bash
cd quantfund
pip install -e ".[dev]"
pytest -q            # 112 testes
```

## Uso

```bash
# 1. baixar histórico oficial (klines + funding) para data_cache/
aqhf download --symbols BTCUSDT,ETHUSDT,SOLUSDT --tf 15m --days 365

# 2. backtest do fundo completo (3 motores + Master + Risk), resultado líquido
aqhf backtest --symbols BTCUSDT,ETHUSDT,SOLUSDT --tf 15m --trades-csv trades.csv

# 3. backtest de um motor isolado
aqhf backtest --symbols BTCUSDT --standalone trend_momentum

# 4. walk-forward + Deflated Sharpe + Monte Carlo
aqhf walkforward --symbols BTCUSDT,ETHUSDT --strategy vol_breakout --train 120 --test 30
```

API (somente leitura + kill switch):

```bash
export AQHF_OPERATOR_TOKEN=...   # exigido para kill switch / reset de breakers
uvicorn "aqhf.api.app:create_app" --factory --port 8000
```

## Garantias implementadas e testadas

- **Sem look-ahead**: testes truncam o futuro e verificam que indicadores, regime, MTF, sinais e
  trades passados não mudam; entradas executam na abertura seguinte; stop é verificado antes do alvo.
- **Resultado líquido**: taxas maker/taker, slippage (bps + fração do ATR) e funding; identidade
  contábil `patrimônio final = inicial + Σ P&L líquido` verificada em teste.
- **Risco**: `RiskLimits` imutável e validado em faixa (0,25–1% por trade etc.); nenhuma rota da API altera
  limites; breakers críticos (drawdown, reconciliação, kill switch) só liberados pelo operador.
- **Sem martingale**: reforço apenas em posição vencedora, com stop ajustado para manter o risco total ≤ planejado.
- **Binance**: assinatura validada contra o exemplo oficial, `Decimal` para preço/quantidade,
  `clientOrderId` determinístico com reconciliação após timeout, cliente sem qualquer função de saque.
- **Modo REAL** exige `AQHF_MODE=real` + `AQHF_REAL_CONFIRM=I_ACCEPT_REAL_TRADING_RISK` + chaves.

## Limitações honestas

- Nenhum resultado de backtest com dados reais foi produzido ainda: o ambiente de desenvolvimento não
  tem acesso de rede à Binance. Os testes usam dados **sintéticos** apenas para validar o software.
- Parâmetros padrão das estratégias são pontos de partida da literatura, **não** otimizados nem validados.
- Preço de liquidação usa taxa de manutenção fixa (tier 1); a Etapa 4 usará `leverageBracket`.
- Histórico de OI/Long-Short da Binance cobre ~30 dias; book histórico não existe na API.
- Survivorship bias: mitigação exige incluir contratos deslistados (data.binance.vision) — pendente na Etapa 6.
