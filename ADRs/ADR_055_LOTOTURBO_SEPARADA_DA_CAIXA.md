# ADR 055 — LotoTurbo no painel, separada da Caixa

**Status:** Accepted (Kleyson, 2026-12-25: "Pode montar a Lotofacil Turbo na sua aba com suas regras separadas da Caixa"); publicação depende de aprovação
**Data:** 2026-12-25
**Tipo:** Nova loteria no painel
**Alterada por:** ADR 056 (as faixas do item 3 passam a vir do histórico da Turbo)

## Contexto

O painel passa a acompanhar a Lotofácil Turbo, da Lotobanca: 15 dezenas de 25, um
sorteio por hora. Os números dos sorteios dela (4082, por exemplo) se confundem com os
concursos da Caixa, e a regra de prêmio é outra: só 15 acertos, com cartões de 17 a 23.

## Decisão

1. Tabelas próprias, `turbo_draws` e `turbo_lots`. Se os lotes ficassem em
   `generation_events`, a conferência automática os compararia com um concurso da Caixa.
2. O lote guarda os horários que disputa, de 1 a 24 seguidos. Os acertos são calculados
   na leitura, a partir do sorteio de cada horário. Não há conferência gravada.
3. O gerador é o da ADR 052, sem mudança, e a Lei 15 também não muda. As faixas vêm dos
   concursos oficiais da Caixa, porque 4.081 sorteios da Turbo mostraram os mesmos
   padrões. Só as dezenas repetidas são contadas sobre o último sorteio da Turbo.
4. Os resultados chegam pela extensão do Chrome do dono do painel, que copia a lista recebida
   pela página da Lotobanca. O servidor não acessa o site nem guarda login de lá.
5. Um resultado gravado não é trocado por outra leitura; a diferença vai para o log.

## Consequências

- Sem a página "ao vivo" aberta no Chrome, os resultados não chegam. A tela avisa
  quantos sorteios faltam.
- A tabela de prêmios é copiada à mão e pode ficar velha.
- Se a Lotobanca mudar o site, a leitura para até a extensão ser ajustada.
