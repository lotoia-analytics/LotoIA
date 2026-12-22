# Refazer as conferências gravadas

Até 22/12/2026, o painel conferia um cartão fixo no lugar dos jogos de 15 dezenas, deixava jogos de
fora em lotes de 16 a 18 dezenas e tinha conferências contra um resultado falso do concurso 3717.

A rotina `refazer-conferencias` (GitHub Actions) recalcula cada conferência com as dezenas do jogo
gerado e o resultado de `lotofacil_official_history`.

- `simular`: só conta o que mudaria.
- `aplicar`: copia os dados atuais e corrige, em uma única transação. Nenhuma linha é apagada.

As conferências anteriores ficam em:

- `reconciliation_runs_copia_20261222`
- `reconciliation_games_copia_20261222`
- `generation_events_conferencia_copia_20261222`

A memória científica antiga não é alterada.
