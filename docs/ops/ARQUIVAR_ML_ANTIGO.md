# Arquivar o histórico do ML antigo

O ML e a calibração antiga saíram do painel (ADR 053). O que eles gravaram fica guardado em cópias
no mesmo banco, e as tabelas originais ficam vazias.

A rotina `arquivar-ml-antigo` (GitHub Actions) só roda a pedido do dono, com o código da main.

- `simular`: só conta as linhas.
- `aplicar`: copia, confere a cópia linha a linha e esvazia a original, em uma única transação.

| Original | Cópia |
|---|---|
| `scientific_institutional_memory` | `scientific_institutional_memory_copia_20261222` |
| `scientific_calibration_decisions` | `scientific_calibration_decisions_copia_20261222` |
| `ml_diagnostic_decisions` | `ml_diagnostic_decisions_copia_20261222` |
| `calibration_runs` | `calibration_runs_copia_20261222` |

Lotes, jogos, conferências e resultados oficiais não são tocados.

## Desfazer

Para cada tabela: `INSERT INTO <original> SELECT * FROM <cópia> ON CONFLICT (id) DO NOTHING;`
