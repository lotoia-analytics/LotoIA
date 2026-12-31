# ADR 058 — Consulta livre do dono, com SQL montado pelo Gemini

**Status:** Proposta; publicação depende da aprovação de Kleyson
**Data:** 2026-12-31
**Tipo:** Complementa a ADR 057

## Contexto

Quando a pergunta foge das consultas prontas, o bot não sabe responder. Kleyson pediu a consulta livre
(2026-12-31): o Gemini monta a consulta e a LotoIA executa.

## Decisão

1. As consultas prontas continuam primeiro. Só o que elas não cobrem vira consulta livre.
2. O SQL do Gemini é tratado como não confiável e **nunca roda no PostgreSQL**. Ele roda em um SQLite na
   memória, criado a cada pergunta com uma cópia dos sorteios e dos prêmios. Clientes, pagamentos e
   conversas não existem nesse banco, e nada que aconteça nele volta para o oficial.
3. O SQLite aceita só leitura (autorizador e `query_only`), uma instrução por vez, sem anexar arquivos, sem
   recursão, com 6 segundos e 15 linhas no máximo.
4. O Gemini recebe a pergunta e a descrição das tabelas, nunca os resultados. Se a consulta falhar, ele tem
   uma chance de corrigir.
5. A resposta diz o que foi calculado, até qual concurso, e que a conta foi montada por IA.

## Consequências

- O Gemini pode entender mal a pergunta e a conta sair diferente do pedido. Por isso o item 5.
- A Lei nº 001 segue valendo: o PostgreSQL é a fonte, e a cópia é descartada no fim da pergunta.
- Cada consulta livre usa de duas a três chamadas do limite grátis, em vez de uma.
