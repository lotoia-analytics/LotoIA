# Resultado da Caixa pelo computador

A Caixa responde 403 aos servidores (Railway, GitHub Actions), mas aceita consultas de um computador no Brasil.
Uma tarefa do Windows busca o resultado e entrega ao LotoIA. Com o computador desligado, vale o espelho
(`caixa_api_client.py`), como antes.

## Como funciona

1. A cada 10 minutos, `busca_caixa.ps1` pergunta à API (`GET /internal/resultado-oficial`) qual concurso falta.
   A Caixa só é consultada depois do horário de um sorteio, ou enquanto faltarem os valores dos prêmios.
2. Se faltar algum, consulta a Caixa e envia a resposta (`POST /internal/resultado-oficial`).
3. A API confere tudo e grava. Só aceita o último concurso ou o seguinte, e nunca troca dezenas já gravadas.

## Segurança

O instalador cria uma chave aleatória que fica só no computador. O repositório guarda apenas o SHA-256 dela,
em `INTAKE_KEY_SHA256` (`src/lotoia/ingestion/official_result_intake.py`). Vazio, a entrada recusa tudo.

## Instalar, trocar de computador e remover

- Instalar: rode `scripts/windows/instalar_busca_caixa.ps1` no PowerShell, sem administrador, e publique o código
  mostrado em `INTAKE_KEY_SHA256`. Só um computador vale por vez. Rodar de novo no mesmo computador mantém a chave.
- Registro: `%LOCALAPPDATA%\LotoIA\registro.txt`.
- Remover: `Unregister-ScheduledTask -TaskName 'LotoIA - Resultado da Caixa' -Confirm:$false` e apague
  a pasta `%LOCALAPPDATA%\LotoIA`.
