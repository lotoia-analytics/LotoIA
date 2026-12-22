# ADR 052 — Geração espalhada dentro dos padrões oficiais

**Status:** Accepted (aprovado por Kleyson em 2026-12-22)
**Data:** 2026-12-22
**Tipo:** Novo gerador padrão do painel, reversível

## Contexto

Os lotes gerados até aqui traziam jogos muito parecidos entre si. Jogos parecidos
acertam ou erram juntos, o que reduz a chance de o lote ter ao menos um prêmio.
Para 16 dezenas ou mais, o cartão era o núcleo de 15 somado a reservas fixas.

A memória usada na calibração aprendia dos próprios jogos gerados, e não dos
resultados oficiais. Um exemplo: ela limitava a média de repetição do concurso
anterior a 7,5, quando a média real é 9.

## Decisão

1. A memória passa a varrer **todos os concursos oficiais** e a guardar, por
   padrão e por tamanho de cartão, a faixa em que cerca de 95% dos sorteios caem
   (`src/lotoia/statistics/official_pattern_memory.py`). Ela é recalculada dos
   resultados oficiais a cada lote, sem tabela nova.
2. O painel gera candidatos dentro dessas faixas e escolhe os que menos se
   repetem entre si (`src/lotoia/generation/spread_batch.py`).
3. Vale para cartões de 15 a 23 dezenas. O cartão é gerado direto no tamanho
   pedido. O núcleo de 15 exigido pelo registro do CORE_002 é um recorte do
   próprio cartão, e as reservas são as demais dezenas dele.
4. O ML, a calibração autorizada e a memória científica antiga não escolhem jogos
   neste caminho. Os dados continuam no banco e nada é apagado.

## Limites

- A Lei 15 e suas constantes não são alteradas. Este gerador não usa o núcleo
  congelado como cartão nem o modifica.
- Sem vazamento temporal: a memória só lê concursos anteriores ao concurso alvo.
- As faixas não preveem dezenas. Quase todos os padrões são iguais aos do acaso.
- O espalhamento aumenta a chance de **ao menos um** jogo premiado no lote. Não
  muda a chance de cada jogo nem o retorno médio.

## Validação

Simulação walk-forward com o código deste gerador: 20 cartões de 15 dezenas para
cada um dos últimos 2.860 concursos, lendo só os concursos anteriores.

| Medida | Ao acaso | Este gerador |
|---|---|---|
| Lotes com ao menos um jogo de 11+ | 89,7% | 95,3% |
| Lotes com ao menos um jogo de 12+ | 30,3% | 33,9% |
| Média de acertos por jogo | 8,99 | 9,00 |
| Jogos com 11+ | 10,5% | 10,4% |

## Rastreabilidade

Cada lote grava em `spread_generation` a semente, a sobreposição, o último
concurso lido e as faixas usadas.

## Como reverter

O gerador anterior saiu do código na ADR 053, e a variável
`LOTOIA_SPREAD_GENERATION` deixou de existir. Para voltar a ele, reverta o merge
da ADR 053.
