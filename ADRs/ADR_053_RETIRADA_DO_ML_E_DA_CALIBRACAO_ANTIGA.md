# ADR 053 — Retirada do ML e da calibração antiga do painel

**Status:** Accepted (aprovado por Kleyson em 2026-12-22)
**Data:** 2026-12-22
**Tipo:** Retirada de código e atualização do painel

## Contexto

Desde a ADR 052, os jogos do painel saem dos padrões oficiais e do espalhamento. O
ML, a calibração autorizada e a memória científica antiga não escolhiam mais nenhum
jogo, mas continuavam no código, nas telas e na gravação dos lotes. A opção
"Volume + Cobertura" era a única que ainda usava o caminho antigo.

## Decisão

1. Sai do painel tudo o que era do ML e da calibração antiga: telas, cálculos,
   gravações, módulos e testes. Sai também a opção "Volume + Cobertura".
2. Há um só caminho de geração: o da ADR 052.
3. As telas passam a mostrar o que o sistema faz hoje:
   - **Painel Inicial**: resultado das conferências por tamanho de cartão, ao lado
     do que o acaso daria.
   - **Cobertura Estrutural**: um lote contra as faixas da memória dos padrões.
   - **Cobertura Nova**: todos os lotes somados, por tamanho de cartão.
   - **Histórico Analítico**: lotes a conferir. **Histórico Institucional**: todos.
   - Em 2026-12-22 o menu passou a cinco botões: Cobertura reúne as duas
     coberturas, Histórico reúne os dois históricos e a simulação fica dentro
     de Conferir Resultados.
4. Sair da Cobertura Estrutural não apaga mais lotes. A limpeza é só pelo botão.
5. Sai o botão "Conferir eventos pendentes". Ele comparava o lote com os dez últimos
   concursos, inclusive os anteriores ao concurso alvo, e o tirava da fila antes do
   sorteio dele.
6. O histórico gravado pelo ML é copiado, conferido e só então esvaziado
   (`docs/ops/ARQUIVAR_ML_ANTIGO.md`).

## O que continua

- A Lei 15 e suas constantes, a proteção do histórico, a etiqueta
  `STRUCT_LEI15_CORE_CANDIDATE_002_*` gravada nos lotes e a trava
  `LOTOIA_LEI15_CORE_002_GENERATION_ENABLED`.
- Os lotes antigos, inclusive os de "Volume + Cobertura", com suas conferências.
- O gerador `basic_generator.py` e o ML que ele usa. A parte de clientes, o
  `admin_app` e a linha de comando ainda dependem deles.

## Como reverter

Reverter o merge desta ADR e devolver as cópias às tabelas originais, como descrito
em `docs/ops/ARQUIVAR_ML_ANTIGO.md`.
