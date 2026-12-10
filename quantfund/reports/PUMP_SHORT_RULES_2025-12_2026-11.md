# Teste das regras de SHORT em pumps (configuradas no painel de notificações do operador)

**Período:** 01/12/2025 a 30/11/2026 (out-nov/2025 só para aquecer os indicadores)
**Universo:** todos os 935 contratos USDT-M que já existiram, incluindo deslistados (sem survivorship bias).
**Fonte:** data.binance.vision, klines de 5m e funding real.
**Scripts:** `scripts/pump_short_events.py` (disparos) e `scripts/pump_short_analysis.py` (análise).

## Regras testadas (todas SHORT, "qualquer token", tempo real)

| Regra | Condição | TF | Rearme |
|---|---|---|---|
| Short media | Distância da MME9 ≥ 40% **e** intervalo do candle ≥ 30% | 15m | 1 min após encerrar |
| Ifr5 | IFR14 cruza para cima de 98 **e** intervalo ≥ 5% | 5m | 60 min após disparar |
| Ifr4h | IFR14 cruza para cima de 97 | 4h | 60 min após disparar |
| Diario | IFR14 cruza para cima de 98 | 1d | 60 min após disparar |
| Short ifr | IFR14 cruza para cima de 97 **e** intervalo ≥ 5% | 15m | 1 min após encerrar |

Também aplicado: no máximo uma posição por token ("já existe posição no token" → bloqueada).

## Como o "tempo real" foi simulado

- **IFR:** preço exato p* em que o IFR de Wilder atinge o limite dentro do candle, a partir das
  médias do candle anterior. Validado: o IFR recalculado no preço de entrada dá exatamente o limite.
  Entrada = max(p*, abertura).
- **Intervalo do candle:** a mínima acumulada até o disparo vem dos sub-candles de 5m. Dentro de um
  sub-candle de 5m, assume-se a mínima antes da máxima (otimista para o disparo).
- **MME9:** preço em que a EMA atualizada ao vivo fica D% abaixo do preço.
- **Pessimismo na saída:** na barra do disparo, só a máxima conta (stop), nunca a mínima (alvo).
  Stop é verificado antes do alvo na mesma barra.
- **Custos:** taker 0,05% e slippage de 0,1% na entrada e em stops/saídas a mercado; maker 0,02% no
  alvo e nas entradas escalonadas; funding real (o short recebe funding positivo).

## Problemas de dados encontrados e tratados

1. **Contratos deslistados com preço congelado:** o arquivo continua gerando candles com volume zero.
   Nesses casos o IFR "cruza 97" com qualquer tick, o que produziu milhares de disparos falsos.
   Corrigido: candles sem volume são descartados.
2. **Pavio anômalo:** BABYUSDT em 05/06/2026 09:30, máxima 70× acima do preço num único candle de 5m.
   Esse pavio disparou as 5 regras ao mesmo tempo. Filtro: máxima > 2× o maior entre o fechamento
   anterior e o atual. Isso descartou 3 eventos. Os resultados são mostrados com e sem o filtro.

## 1. Estudo de eventos (independe da regra de saída) — 534 disparos em 203 tokens

Retorno do short sem custos, a partir do preço de disparo:

| Regra | Eventos | Tokens | Mediana 24h | Mediana 3d | % ganho em 3d | MAE 3d mediana | MAE 3d p90 | MAE 3d máx |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Short media | 140 | 74 | +31,8% | +35,3% | 79% | +26% | +177% | +559% |
| Ifr5 | 116 | 80 | +11,8% | +12,8% | 78% | +15% | +106% | +268% |
| Ifr4h | 51 | 37 | +28,0% | +30,8% | 84% | +29% | +104% | +687% |
| Diario | 9 | 7 | −2,8% | +56,6% | 89% | +102% | +342% | +360% |
| Short ifr | 218 | 144 | +10,3% | +15,3% | 77% | +14% | +92% | +451% |

**Leitura:** o padrão existe. Depois desses disparos, o preço tende a devolver o pump (cerca de 77–89%
dos casos estão abaixo da entrada em 3 dias). Mas em **1 de cada 10 eventos o preço ainda sobe
+90% a +340% antes de cair, ou não cai**. Essa cauda decide o resultado.

## 2. Simulação de trades (regras combinadas, filtro de pavio, retorno líquido sobre o notional)

| Saída | Trades | Acerto | Retorno médio/trade | IC 95% (bootstrap) | Dez–Mai | Jun–Nov | Meses + |
|---|---:|---:|---:|---|---:|---:|---:|
| Stop +30%, alvo −20%, máx 3d | 329 | 64% | +0,4% | [−2,0%, +2,8%] | +3,0% | −2,0% | 6/12 |
| Stop +50%, alvo −30%, máx 7d | 310 | 67% | +2,5% | [−1,0%, +6,0%] | +9,0% | −3,6% | 9/12 |
| Escalonado 3× (0/+10%/+20%), stop +35%, alvo −15%, máx 3d* | 329 | 82% | +1,3% | [−0,4%, +3,0%] | +3,2% | −0,5% | 9/12 |
| **Sem stop, alvo −20%, máx 3d, margem isolada 1×** | 298 | 83% | **+7,7%** | **[+4,8%, +10,3%]** | +11,6% | +4,0% | 11/12 |

\* "Short escalonado" do painel não mostra seus parâmetros; o escalonamento acima é **ilustrativo**.

Grade completa (62 saídas × 6 conjuntos de regras): com filtro, 44 de 62 variações são lucrativas
para as regras combinadas. Por regra: Short media 41/62; Short ifr 29/62; Ifr5 27/62; Ifr4h 22/62; Diario 10/62.

### Robustez

- **Slippage de 0,5% por lado:** stop 30/20 vira −0,2%; escalonado +1,1%; sem stop +7,1%.
- **Só tokens com volume 24h ≥ US$ 5 mi** (73% dos eventos): sem stop +8,3% (n=235).
- **Posições simultâneas:** no máximo 6 a 12, conforme a saída.
- **Os 5 piores trades sem stop** perderam cerca de 100% do notional (liquidação), por exemplo RAVE (+690%) e AKE (+450%).

## Conclusões

1. **Com stop (20–50%), o resultado não é estatisticamente distinguível de zero.** O stop é atingido
   justamente nos pumps que continuam, e é ali que está o risco. Os ganhos ficaram no 1º semestre;
   no 2º, todas as variantes com stop foram negativas.
2. **A única variante com intervalo de confiança positivo é sem stop, sem alavancagem (margem isolada 1×).**
   Ela ganha porque deixa o preço subir até +100% antes da liquidação. Com alavancagem L, a liquidação
   vem em cerca de +100/L%, o que na prática vira um stop. A 3× ela se comporta como o modelo de stop +30%,
   que é neutro. **A vantagem existe apenas sem alavancagem**, o que exige 100% de margem por posição
   e aceita perdas de 100% do valor alocado em alguns trades por ano.
3. **Short media e Ifr4h** são as regras com melhor relação sinal/ruído. **Diario** tem poucos
   eventos (9) e MAE mediano de +102%, ou seja, o preço costuma dobrar antes de cair. **Ifr5 e Short ifr**
   são as mais fracas, mas as mais frequentes.
4. **Deterioração:** o retorno médio caiu de forma consistente do 1º para o 2º semestre em todas as variantes.

## Limitações

- Um ano de dados e cerca de 300 trades. A cauda (pumps de 5–7×) é rara, e um único evento extremo
  a mais muda o resultado da variante sem stop.
- 372 combinações testadas: os "melhores" números são seleção in-sample. Os números da tabela 2 foram
  escolhidos como referência antes de ver a grade, mas a grade inteira foi vista.
- Execução: assume que o short abre no preço exato do disparo. Em pumps rápidos e ilíquidos pode haver
  atraso, e no extremo restrição de abertura de shorts pela exchange.
- Liquidação modelada como perda de 100% do notional a 1×, sem tiers de manutenção e sem
  ADL/fechamento forçado em deslistagem.
- Os parâmetros reais do "Short escalonado" não foram fornecidos.
