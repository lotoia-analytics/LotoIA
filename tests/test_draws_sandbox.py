"""O SQL montado por IA só lê a cópia dos sorteios, com limite de tempo e de linhas."""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest

from lotoia.models.draw import Draw
from lotoia.statistics.contest_queries import ContestHistory
from lotoia.statistics.draws_sandbox import SandboxError, build_sandbox, run_query

LOW, HIGH = list(range(1, 16)), list(range(11, 26))


@pytest.fixture
def base() -> Iterator[sqlite3.Connection]:
    draws = [
        Draw(contest=1, date="28/12/2026", numbers=LOW),
        Draw(contest=2, date="29/12/2026", numbers=LOW),
        Draw(contest=3, date="30/12/2026", numbers=HIGH),
    ]
    connection = build_sandbox(ContestHistory.build(draws), [(3, 15, 777989.96, 2)])
    yield connection
    connection.close()


def _rows(base: sqlite3.Connection, sql: str) -> list[tuple]:
    return list(run_query(base, sql, limit=15).rows)


def test_tables_describe_the_draws(base: sqlite3.Connection) -> None:
    assert _rows(base, "SELECT data, dia_semana, soma, pares, impares, repetidas, maior_sequencia, jogo FROM concursos") == [
        ("2026-12-28", "segunda", 120, 7, 8, None, 15, "01 02 03 04 05 06 07 08 09 10 11 12 13 14 15"),
        ("2026-12-29", "terça", 120, 7, 8, 15, 15, "01 02 03 04 05 06 07 08 09 10 11 12 13 14 15"),
        ("2026-12-30", "quarta", 270, 7, 8, 5, 15, "11 12 13 14 15 16 17 18 19 20 21 22 23 24 25"),
    ]
    assert _rows(base, "SELECT par, primo, linha, coluna FROM dezenas WHERE dezena = 13") == [(0, 1, 3, 3)]


def test_pairs_windows_and_ctes_work(base: sqlite3.Connection) -> None:
    pairs = """SELECT a.dezena AS dezena_1, b.dezena AS dezena_2, count(*) AS vezes FROM sorteadas a
        JOIN sorteadas b ON b.concurso = a.concurso AND a.dezena < b.dezena
        GROUP BY 1, 2 ORDER BY vezes DESC, 1, 2 LIMIT 1;"""
    assert _rows(base, pairs) == [(11, 12, 3)]
    window = "WITH x AS (SELECT soma - lag(soma) OVER (ORDER BY concurso) AS d FROM concursos) SELECT max(d) FROM x"
    assert _rows(base, window) == [(150,)]


def test_rows_are_limited_and_tables_reported(base: sqlite3.Connection) -> None:
    result = run_query(base, "SELECT dezena FROM sorteadas", limit=5)
    assert len(result.rows) == 5 and result.truncated
    assert result.tables == {"sorteadas"}


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM concursos",
        "UPDATE concursos SET soma = 0",
        "INSERT INTO premios VALUES (9, 15, 1, 1)",
        "DROP TABLE sorteadas",
        "CREATE TABLE x (a)",
        "CREATE TEMP TABLE x AS SELECT 1",
        "ATTACH DATABASE '/etc/passwd' AS x",
        "ATTACH DATABASE '/tmp/fuga.db' AS x",
        "VACUUM INTO '/tmp/fuga.db'",
        "PRAGMA query_only = OFF",
        "PRAGMA database_list",
        "SELECT * FROM pragma_database_list",
        "SELECT load_extension('/tmp/x.so')",
        "SELECT randomblob(1000000000)",
        "SELECT 1; DROP TABLE concursos",
        "BEGIN",
        "SELECT * FROM lotoia_clients",
        "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) SELECT count(*) FROM n",
        "",
        "SELECT " + "1," * 5000 + "1",
        "SELECT '\x00'",
    ],
)
def test_everything_but_reading_the_draws_is_refused(base: sqlite3.Connection, sql: str) -> None:
    before = Path("/tmp/fuga.db").exists()
    with pytest.raises(SandboxError):
        run_query(base, sql, limit=15)
    assert Path("/tmp/fuga.db").exists() == before
    assert _rows(base, "SELECT count(*), sum(soma) FROM concursos") == [(3, 510)]


def test_huge_text_is_not_built(base: sqlite3.Connection) -> None:
    """Conforme a versão do SQLite, o texto grande demais vira erro ou vem vazio."""
    try:
        rows = _rows(base, "SELECT replace(printf('%100000000s', 'x'), ' ', 'y')")
    except SandboxError:
        return
    assert len(rows[0][0] or "") <= 100_000


def test_endless_query_is_stopped(base: sqlite3.Connection) -> None:
    started = time.monotonic()
    with pytest.raises(SandboxError):
        run_query(
            base,
            "SELECT count(*) FROM sorteadas a, sorteadas b, sorteadas c, sorteadas d, sorteadas e, sorteadas f",
            limit=15,
            max_seconds=0.2,
        )
    assert time.monotonic() - started < 2
    assert _rows(base, "SELECT count(*) FROM concursos") == [(3,)]


def test_tier_without_winners_stays_out_of_the_lowest_and_average_prize() -> None:
    draws = [Draw(contest=n, date="01/12/2026", numbers=LOW) for n in (1, 2, 3)]
    prizes = [(1, 15, 100.0, 1), (2, 15, 0.0, 0), (3, 15, 300.0, 2)]
    with closing(build_sandbox(ContestHistory.build(draws), prizes)) as connection:
        sql = "SELECT min(valor), avg(valor), count(valor), sum(ganhadores = 0) FROM premios WHERE acertos = 15"
        assert run_query(connection, sql, limit=5).rows == ((100.0, 200.0, 2, 1),)
