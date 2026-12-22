"""Executa uma consulta somente leitura e imprime o resultado cifrado.

Roda no GitHub Actions (.github/workflows/consulta-banco.yml). Os registros de
um repositorio publico sao publicos, entao nada do banco, nem mensagens de erro,
pode ser impresso sem cifrar.
"""

from __future__ import annotations

import gzip
import json
import os
import re
import subprocess
import sys

import psycopg

MAX_ROWS = 5000
MAX_BYTES = 2_000_000
STATEMENT_TIMEOUT = "60s"
# Papel nativo do PostgreSQL 14+: le todas as tabelas e nao grava em nenhuma.
READ_ROLE = "pg_read_all_data"

RECIPIENT = re.compile(r"age1[0-9a-z]{58}")
ALLOWED_START = re.compile(r"(select|with|table|values|show|explain)\b", re.IGNORECASE)
LEADING_NOISE = re.compile(r"(\s+|--[^\n]*(\n|$)|/\*.*?\*/)+", re.DOTALL)
# set_config poderia desfazer o papel restrito dentro da propria consulta.
FORBIDDEN = re.compile(r"set_config", re.IGNORECASE)


class QueryRefused(ValueError):
    """A consulta nao segue as regras de leitura."""


def check_sql(sql: str) -> str:
    noise = LEADING_NOISE.match(sql)
    body = sql[noise.end() :] if noise else sql
    if not ALLOWED_START.match(body):
        raise QueryRefused("use SELECT, WITH, TABLE, VALUES, SHOW ou EXPLAIN")
    if FORBIDDEN.search(body):
        raise QueryRefused("set_config nao e permitido")
    return body


def run_query(database_url: str, sql: str) -> dict:
    sql = check_sql(sql)
    # Aceita tambem o formato do SQLAlchemy (postgresql+psycopg2://).
    database_url = re.sub(r"^(postgres(?:ql)?)\+\w+://", r"\1://", database_url)
    with psycopg.connect(database_url, connect_timeout=20) as conn:
        conn.read_only = True
        try:
            with conn.cursor() as cur:
                cur.execute(f"SET LOCAL statement_timeout = '{STATEMENT_TIMEOUT}'")
                cur.execute("SET LOCAL lock_timeout = '5s'")
                cur.execute(f"SET LOCAL ROLE {READ_ROLE}")
                cur.execute(
                    "SELECT current_user, current_setting('transaction_read_only')"
                )
                if cur.fetchone() != (READ_ROLE, "on"):
                    raise QueryRefused("a sessao nao ficou somente leitura")
                # prepare=True usa o protocolo estendido, que so aceita um comando.
                cur.execute(sql, prepare=True)
                columns = [column.name for column in cur.description or []]
                rows = cur.fetchmany(MAX_ROWS + 1)
        finally:
            conn.rollback()
    return {
        "ok": True,
        "columns": columns,
        "rows": rows[:MAX_ROWS],
        "truncated": len(rows) > MAX_ROWS,
    }


def encrypt(result: dict, recipient: str) -> str:
    payload = json.dumps(result, ensure_ascii=False, default=str).encode()
    packed = gzip.compress(payload)
    if len(packed) > MAX_BYTES:
        error = {"ok": False, "error": "resultado grande demais; filtre a consulta"}
        packed = gzip.compress(json.dumps(error).encode())
    done = subprocess.run(
        ["age", "--armor", "-r", recipient], input=packed, capture_output=True, check=True
    )
    return done.stdout.decode()


def main() -> int:
    with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as handle:
        inputs = json.load(handle)["inputs"]
    recipient = inputs["chave_publica"].strip()
    if not RECIPIENT.fullmatch(recipient):
        print("Chave publica invalida; nada foi consultado.")
        return 1
    try:
        result = run_query(os.environ["DATABASE_URL"], inputs["sql"])
    except Exception as exc:  # o detalhe pode conter dados: so sai cifrado
        result = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    print(encrypt(result, recipient))
    print("Consulta concluida." if result["ok"] else "Consulta falhou; motivo cifrado acima.")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
