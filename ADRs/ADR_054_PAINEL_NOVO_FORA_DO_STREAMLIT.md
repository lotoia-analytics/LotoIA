# ADR 054 — Painel novo, fora do Streamlit

**Status:** Accepted (Kleyson escolheu "Construir o painel novo" em 2026-12-23); publicação ainda depende de aprovação
**Data:** 2026-12-23
**Tipo:** Nova interface e separação de código

## Contexto

O painel em Streamlit limita o visual e a navegação, e Kleyson o achou arcaico. A
geração e a conferência dos lotes estavam dentro da tela, em
`dashboard/institutional_app.py`, e nenhuma outra tela conseguia usá-las.

## Decisão

1. A geração e a conferência viram serviços sem tela: `lotoia.operations.lot_creation`
   e `lotoia.operations.lot_checking`. O gerador é o mesmo da ADR 052
   (`build_spread_generation_payload`), só mudou de arquivo. A Lei 15 não muda.
2. O painel novo fica em `backend/panel/`: uma API em FastAPI com login e uma tela
   em HTML e JavaScript servida por ela. Não há etapa de construção nem Node.
3. Ele lê e grava as mesmas tabelas do painel atual. Um lote gerado em um aparece e
   pode ser conferido no outro.
4. O login usa os mesmos usuários (`institutional_users`) e só aceita o papel
   `admin`. A sessão fica em `auth_sessions`, com `runtime_origin = painel_novo`, vale
   30 dias e vai em um cookie que o JavaScript não lê.
5. Os dois painéis ficam no ar lado a lado. O antigo só é desligado, e o código dele
   removido, com aprovação de Kleyson.

## O que o painel novo grava de diferente

Os cartões, os acertos e os prêmios são iguais aos do painel atual para a mesma
semente. Mudam só os dados de apoio: a origem do lote é `painel`, o identificador do
lote ganha um sufixo único, e deixam de ser repetidos em cada cartão os campos que
já estão no lote.

## Consequências

- Mais um serviço no Railway enquanto os dois existirem.
- Mudança em regra de geração ou de conferência precisa valer nos dois até o antigo
  sair. As leituras (`lot_cards`, `contest_queries`, `lot_report`) já são as mesmas.
- Como publicar e como voltar atrás: `docs/ops/PAINEL_NOVO.md`.
