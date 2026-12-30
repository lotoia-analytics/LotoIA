# Painel novo (ADR 054)

Código em `backend/panel/`. A tela fica em `backend/panel/web/` e não precisa ser
construída: o servidor entrega os arquivos como estão.

## Publicar no Railway, ao lado do painel atual

Criar um serviço a partir deste repositório, branch `main`, e em **Settings**:

| Campo | Valor |
|-------|-------|
| Builder | Nixpacks |
| Start Command | `python -m uvicorn backend.panel.app:app --host 0.0.0.0 --port $PORT` |
| Healthcheck Path | `/health` |
| Healthcheck Timeout | 300 s |
| Restart Policy | On Failure, 5 tentativas |

Variáveis: as mesmas do serviço do painel atual, por referência. Precisa de
`DATABASE_URL` e respeita `LOTOIA_LEI15_CORE_002_GENERATION_ENABLED`. Com
`LOTOIA_ADMIN_EMAIL` e `LOTOIA_ADMIN_PASSWORD`, cria o primeiro usuário se não houver
nenhum.

O serviço recusa subir na nuvem sem PostgreSQL.

## Voltar atrás

Desligar o serviço novo. O painel atual não depende dele, e os lotes gerados no novo
continuam no banco e aparecem no atual.

## Aba aberta durante uma publicação

O navegador confere os arquivos a cada carregamento (`no-cache`), mas uma aba aberta
continua com o código antigo na memória, mesmo depois de um novo login. Por isso toda
resposta leva `X-Panel-Version`. Quando ela muda, a tela mostra "O painel foi
atualizado" e recarrega sozinha na próxima troca de tela ou no login.

## Rodar para testar

```bash
DATABASE_URL=postgresql+psycopg2://... python -m uvicorn backend.panel.app:app --port 8600
python -m pytest tests/panel
```

## Segurança

- Cinco senhas erradas em 15 minutos travam aquele endereço; sessenta, de qualquer
  origem, travam o login de todos pelo mesmo tempo. A contagem fica na memória e zera
  quando o serviço reinicia.
- Encerrar todas as sessões: `UPDATE auth_sessions SET status = 'ended' WHERE
  runtime_origin = 'painel_novo'`.

## Apostar

O botão "Apostar" de um lote mostra um cartão por vez para marcar no app da Caixa. O
painel não registra nem paga a aposta. O "Já joguei" só grava o cartão e o preço do
dia em `placed_bets`, tabela criada quando o serviço sobe.

"Copiar cartão" e "Copiar lote", ali e no Histórico, copiam os cartões com um jogo por
linha (`01 05 10 ...`). "Copiar lote" leva todos os cartões, também os já jogados.

O preço vem de `DEFAULT_STAKE_PRICE` (R$ 3,50 por aposta de 15 dezenas). Se a Caixa
mudar o preço, mude ali: o que já foi marcado guarda o valor antigo. A tela Gerar usa o mesmo preço para
mostrar o valor por cartão e o total; de 21 a 23 dezenas a Caixa não aceita, e não há valor.

## Resultados

O menu "Resultados" existe na Lotofácil e na Lotofácil Turbo, com a mesma tela
(`web/pages/resultados.js`) e cada uma com os próprios sorteios: quantas vezes cada dezena
saiu e a lista dos últimos 20 a 300.

## Gastos e prêmios

O menu "Gastos" mostra, por mês, quanto foi apostado, quanto voltou e o saldo
(`GET /api/money` e `GET /api/turbo/money`). As contas da Caixa e da Lotofácil Turbo são
separadas.

- Só conta o que foi marcado com "Já joguei". Lote gerado e não marcado fica fora.
- A aposta e o prêmio dela contam no mês em que ela foi marcada.
- Aposta sem resultado já entra no gasto e aparece como "esperando sorteio". Prêmio sem
  valor publicado fica fora do saldo e aparece como "a divulgar".
- Na Turbo, marca-se o lote inteiro, com o valor por cartão, em `turbo_bets`, tabela
  criada quando o serviço sobe.

## Bolões

O menu "Bolões" organiza bolões entre conhecidos do dono. Ele registra as apostas no app da
Caixa, no próprio nome, e acerta o dinheiro com o grupo. O painel não vende cotas nem recebe
pagamento.

- Cada bolão usa um lote inteiro da Caixa, e um lote só entra em um bolão. O dinheiro dele
  fica fora de "Gastos".
- Vão para o grupo só os cartões marcados com "Já joguei" na hora do envio. Eles e o custo
  ficam gravados em `pools`; marcar ou desmarcar depois não muda o bolão.
- Abaixo do mínimo de cotas, ou depois do sorteio, o envio é recusado. As cotas livres ficam
  com o organizador.
- O painel não tem acesso ao WhatsApp: grava o pedido, e o serviço do bot (`backend.main`)
  envia em até meio minuto (`src/lotoia/clients/pool_sender.py`). **Os dois serviços precisam
  estar na mesma versão.** O resultado sai sozinho depois da conferência; com prêmio sem
  valor publicado, espera até uma hora.
- Depois de cinco falhas, o envio daquela pessoa para até o "Tentar de novo". Trocar o número
  manda as mensagens de novo.
- O bot não responde aos participantes que citam a Lotofácil, para não entrar na conversa com
  o dono. A primeira mensagem de cada pessoa recebe as boas-vindas; "TESTE" e "ASSINAR"
  continuam valendo.
- As tabelas `pools` e `pool_members` são criadas quando o serviço sobe.

## Lotofácil Turbo

A Lotofácil Turbo (da Lotobanca) tem tela, lotes e regras próprios, em
`#/turbo`, nas tabelas `turbo_draws` e `turbo_lots`, criadas quando o serviço sobe. Nada
dela entra nos lotes, na conferência ou nos prêmios da Caixa (ADR 055).

- **Resultados:** a extensão do Chrome lê a lista que a página "ao vivo" da Lotobanca
  recebe e manda para `POST /api/turbo/draws`, com o login do painel. Sem a página
  aberta, nada chega; ao abrir, ela recupera até 100 sorteios.
- **Geração:** o gerador é o da Lotofácil, com as faixas tiradas de todos os sorteios da
  `turbo_draws` (ADR 056). Com menos de 100 resultados, ele recusa. O histórico completo,
  do sorteio 1 ao 4083, foi gravado em 25/12/2026.
- **Consultas e Cobertura:** as mesmas telas da Lotofácil, em `/api/turbo/...`, lendo só a
  `turbo_draws` e a `turbo_lots`. Em Analisar cartão só 15 acertos conta.
- **Conferência:** calculada na leitura, sem botão obrigatório. A tela Conferir mostra o que
  espera resultado e o que já foi conferido; "Conferir agora" só relê o banco.
- **Horários:** um sorteio por hora (`DRAW_EVERY`, em `src/lotoia/operations/turbo.py`).
  A contagem vai até a hora do sorteio, como a do site, que em 25/12/2026 ainda mostrava
  o sorteio aberto um minuto antes.
- **Prêmios:** só 15 acertos, com 17 a 23 dezenas. A tabela é `PRIZE_PER_REAL`, no mesmo
  arquivo, copiada do site em 25/12/2026.
