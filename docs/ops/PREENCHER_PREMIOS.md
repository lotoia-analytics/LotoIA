# Preencher os prêmios dos concursos antigos

Até 31/12/2026, só 23 dos 3.867 concursos tinham os valores dos prêmios no banco. A rotina
`preencher-premios` (GitHub Actions) grava os que faltam, com o valor e os ganhadores de cada faixa.

- `simular`: só conta o que mudaria.
- `aplicar`: grava em uma única transação. Nenhuma linha é apagada e prêmio já gravado não muda.

Só entra concurso com as mesmas 15 dezenas do banco e com as cinco faixas no espelho dos resultados.
Os concursos novos não dependem dela: `src/lotoia/operations/contest_prizes.py` tenta, a cada 10
minutos, os 30 mais recentes que ainda estiverem sem valor.
