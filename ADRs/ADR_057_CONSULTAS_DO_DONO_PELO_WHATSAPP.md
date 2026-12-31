# ADR 057 — Consultas do dono pelo WhatsApp em texto livre

**Status:** Accepted (Kleyson, 2026-12-31)
**Data:** 2026-12-31
**Tipo:** Serviço externo novo (Gemini) e cartões por frequência, fora da geração oficial

## Contexto

Kleyson quer perguntar à LotoIA pelo WhatsApp, escrevendo como fala, e receber o que o sistema já
calcula. Também quer jogos montados com as dezenas que mais saem.

## Decisão

1. Só o número do dono (`OWNER_WHATSAPP`) usa as consultas. Para os outros nada muda.
2. O Gemini recebe só o texto da pergunta e devolve campos (tipo de consulta, janela, dezenas).
   Ele não calcula nem escreve a resposta; os números saem dos concursos do banco.
3. CPF, celular e outros números longos são retirados do texto antes do envio.
4. Os cartões por frequência ou atraso (`frequency_cards.py`) usam só a ordem das dezenas. Não passam
   pela Lei 15 nem a alteram e não chegam aos clientes.
5. Sem chave, sem limite ou com o Gemini fora do ar, o dono recebe um aviso e o resto do bot segue.
6. Os jogos pedidos pelo dono são gravados como lote, com o concurso aberto, e entram na conferência
   automática do painel (Kleyson, 2026-12-31: "os jogos tem que ficar salvos para conferência").
7. Perguntas sobre um jogo inteiro ("esse jogo já fez 14?") são lidas sem o Gemini (`game_questions.py`). Só o
   concurso de onde o jogo veio muda o jogo da conversa; um concurso a conferir ou um limite não muda.
8. A pergunta anterior só vai ao Gemini quando a nova é continuação dela, para o período não ser herdado.
9. Um jogo não se repete no mesmo concurso (Kleyson, 2026-12-31). Os lotes do dono, do painel e do WhatsApp, são
   comparados entre si; cada cliente, com os próprios jogos. Dois clientes podem receber jogos iguais.
10. "Quais as 13 dezenas iguais que mais se repetiram?" é consulta pronta (`number_groups.py`): conta todos os grupos
   de 2 a 15 dezenas, com período opcional. Outras condições seguem para a consulta livre.
11. Também são lidas sem o Gemini: acertos do jogo de um concurso em outro, concursos com um valor certo de um padrão
   ("11 pares"), jogos que se repetiram e jogos que ainda não saíram.
12. As perguntas do dono e as respostas ficam gravadas em `owner_questions`, com o horário, para medir os acertos.
   Comandos, cadastro na assinatura e mensagens de clientes não entram; CPF e telefone digitados viram "#".

## Consequências

- No plano grátis, o Google pode usar o texto das perguntas para melhorar os produtos dele.
- Frequência passada não aumenta a chance de acerto; as respostas só descrevem o que já saiu.
