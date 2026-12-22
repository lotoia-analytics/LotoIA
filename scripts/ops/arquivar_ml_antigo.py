"""Arquiva e esvazia o historico do ML e da calibracao antiga (ADR 053).

Uso: python scripts/ops/arquivar_ml_antigo.py simular|aplicar

`aplicar` copia cada tabela para *_copia_20261222, confere a copia linha a linha e so entao
esvazia a original. Tudo ocorre em uma unica transacao: qualquer diferenca desfaz tudo.
Repetir a execucao so arquiva linhas novas. Para desfazer: docs/ops/ARQUIVAR_ML_ANTIGO.md.
"""

from __future__ import annotations

import os
import sys

import psycopg

TABLES = (
    "scientific_institutional_memory",
    "scientific_calibration_decisions",
    "ml_diagnostic_decisions",
    "calibration_runs",
)
SUFFIX = "_copia_20261222"


def _count(cur: psycopg.Cursor, table: str) -> int:
    row = cur.execute(f"SELECT count(*) FROM {table}").fetchone()
    return int(row[0]) if row else 0


def _exists(cur: psycopg.Cursor, table: str) -> bool:
    row = cur.execute("SELECT to_regclass(%s) IS NOT NULL", (table,)).fetchone()
    return bool(row and row[0])


def archive(connection: psycopg.Connection, *, apply: bool) -> dict[str, int]:
    """Devolve, por tabela, as linhas a arquivar, na copia e na original."""
    cur = connection.cursor()
    report: dict[str, int] = {}
    for table in TABLES:
        copy = table + SUFFIX
        report[f"{table}.a_arquivar"] = _count(cur, table)
        if apply:
            cur.execute(f"LOCK TABLE {table} IN ACCESS EXCLUSIVE MODE")
            pending = _count(cur, table)
            cur.execute(
                f"CREATE TABLE IF NOT EXISTS {copy} AS SELECT * FROM {table} WITH NO DATA"
            )
            cur.execute(
                f"INSERT INTO {copy} SELECT o.* FROM {table} o "
                f"WHERE NOT EXISTS (SELECT 1 FROM {copy} c WHERE c.id = o.id)"
            )
            different = cur.execute(
                f"SELECT count(*) FROM {table} o WHERE NOT EXISTS "
                f"(SELECT 1 FROM {copy} c WHERE c.id = o.id AND c::text = o::text)"
            ).fetchone()
            if different != (0,) or _count(cur, copy) < pending:
                raise RuntimeError(f"a copia de {table} nao confere; nada foi alterado")
            # Sem CASCADE: se outra tabela depender desta, a rotina para e desfaz tudo.
            cur.execute(f"TRUNCATE TABLE {table}")
        report[f"{table}.na_copia"] = _count(cur, copy) if _exists(cur, copy) else 0
        report[f"{table}.restantes"] = _count(cur, table)
    return report


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in ("simular", "aplicar"):
        print(__doc__)
        return 2
    apply = sys.argv[1] == "aplicar"
    url = os.environ["DATABASE_URL"].replace(
        "postgresql+psycopg://", "postgresql://", 1
    )
    with psycopg.connect(url) as connection:
        connection.execute("SET lock_timeout = '30s'")
        report = archive(connection, apply=apply)
        if not apply:
            connection.rollback()
    print(f"modo={sys.argv[1]}")
    for key, value in report.items():
        print(f"{key}={value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
