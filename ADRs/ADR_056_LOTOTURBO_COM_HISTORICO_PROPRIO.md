# ADR 056 — LotoTurbo gerada pelo histórico dela

**Status:** Accepted (Kleyson, 2026-12-25: "para gerar o Jogos da LotoTurbo creio que deveira fazer o mesmo"); publicação depende de aprovação
**Data:** 2026-12-25
**Tipo:** Fonte de dados da geração; altera o item 3 da ADR 055

## Contexto

A Lotofácil gera lendo todos os concursos dela no banco. A LotoTurbo usava as faixas dos
concursos da Caixa, porque os sorteios antigos da Turbo não estavam gravados. Agora estão:
4.083 sorteios, do primeiro (17/06/2026) ao das 21h de 25/12/2026, sem falhas na numeração.

## Decisão

1. As faixas da LotoTurbo são aprendidas só da `turbo_draws`, com todos os resultados.
2. O gerador (ADR 052) e a Lei 15 não mudam. A geração da Lotofácil também não.
3. Com menos de 100 resultados a geração é recusada, sem recorrer aos dados da Caixa.

## Consequências

- Cada resultado novo que a extensão traz entra na geração seguinte.
- Os cartões ficam parecidos com os de antes, porque os padrões das duas loterias são quase
  iguais. A chance de acerto não muda.
