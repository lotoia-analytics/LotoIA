"""Banco temporário, só com os resultados dos concursos, para executar consultas montadas por IA.

O texto da consulta não é confiável. O isolamento não depende dela: este banco vive na memória, nasce
de uma cópia dos sorteios e não tem ligação com o PostgreSQL, então não há cliente para ver nem dado
oficial para alterar. Além disso o SQLite recusa tudo o que não for leitura, e há limite de tempo.
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from lotoia.statistics.contest_queries import BOARD_GROUPS, ContestHistory
from lotoia.statistics.official_pattern_memory import LONGEST_RUN, REPEAT, SUM, TOTAL_NUMBERS

MAX_SECONDS = 6.0
MAX_SQL = 4000
WEEKDAYS = ("segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo")

SCHEMA = """
CREATE TABLE concursos (
  concurso INTEGER PRIMARY KEY, data TEXT, ano INTEGER, mes INTEGER, dia INTEGER, dia_semana TEXT,
  jogo TEXT, soma INTEGER, pares INTEGER, impares INTEGER, primos INTEGER, fibonacci INTEGER,
  moldura INTEGER, repetidas INTEGER, maior_sequencia INTEGER,
  ganhadores_15 INTEGER, acumulou INTEGER
);
CREATE TABLE sorteadas (concurso INTEGER, dezena INTEGER, posicao INTEGER, PRIMARY KEY (concurso, dezena));
CREATE INDEX por_dezena ON sorteadas (dezena, concurso);
CREATE TABLE dezenas (dezena INTEGER PRIMARY KEY, par INTEGER, primo INTEGER, fibonacci INTEGER,
  moldura INTEGER, linha INTEGER, coluna INTEGER);
CREATE TABLE premios (concurso INTEGER, acertos INTEGER, valor REAL, ganhadores INTEGER,
  PRIMARY KEY (concurso, acertos));
"""

_ALLOWED = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION}
_FORBIDDEN_FUNCTIONS = {"load_extension", "randomblob", "zeroblob", "readfile", "writefile"}


class SandboxError(ValueError):
    """A consulta foi recusada ou falhou; o texto serve para quem a montou tentar de novo."""


@dataclass(frozen=True)
class SandboxResult:
    columns: tuple[str, ...]
    rows: tuple[tuple[Any, ...], ...]
    truncated: bool
    tables: frozenset[str]


def _date_parts(text: str) -> tuple[Any, ...]:
    for pattern in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            day = datetime.strptime(str(text).strip(), pattern).date()
        except ValueError:
            continue
        return (day.isoformat(), day.year, day.month, day.day, WEEKDAYS[day.weekday()])
    return (None,) * 5


def build_sandbox(
    past: ContestHistory, prizes: Iterable[tuple[int, int, float, int]] = ()
) -> sqlite3.Connection:
    """Copia os sorteios para um banco novo na memória e fecha tudo o que não é leitura."""
    prizes = list(prizes)
    top_winners = {contest: winners for contest, hits, _, winners in prizes if hits == 15}
    base = sqlite3.connect(":memory:")
    base.executescript(SCHEMA)
    marks = {key: past.features[key].tolist() for key in ("pares", "primos", "fibonacci", "moldura")}
    sums, repeats, runs = (past.features[key].tolist() for key in (SUM, REPEAT, LONGEST_RUN))
    base.executemany(
        f"INSERT INTO concursos VALUES ({','.join('?' * 17)})",
        (
            (
                draw.contest,
                *_date_parts(draw.date),
                " ".join(f"{n:02d}" for n in sorted(draw.numbers)),
                sums[i],
                marks["pares"][i],
                len(draw.numbers) - marks["pares"][i],
                marks["primos"][i],
                marks["fibonacci"][i],
                marks["moldura"][i],
                repeats[i] if repeats[i] >= 0 else None,
                runs[i],
                top_winners.get(draw.contest),
                int(top_winners[draw.contest] == 0) if draw.contest in top_winners else None,
            )
            for i, draw in enumerate(past.draws)
        ),
    )
    base.executemany(
        "INSERT INTO sorteadas VALUES (?,?,?)",
        (
            (draw.contest, int(number), position)
            for draw in past.draws
            for position, number in enumerate(sorted(draw.numbers), start=1)
        ),
    )
    base.executemany(
        "INSERT INTO dezenas VALUES (?,?,?,?,?,?,?)",
        (
            (n, *(int(n in BOARD_GROUPS[key][1]) for key in marks), (n - 1) // 5 + 1, (n - 1) % 5 + 1)
            for n in range(1, TOTAL_NUMBERS + 1)
        ),
    )
    # Sem ganhador o valor gravado é 0; vazio, ele fica fora do menor prêmio e da média.
    base.executemany(
        "INSERT INTO premios VALUES (?,?,?,?)",
        ((contest, hits, value if winners else None, winners) for contest, hits, value, winners in prizes),
    )
    base.commit()
    base.execute("PRAGMA query_only = ON")
    base.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 100_000)
    base.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, MAX_SQL)
    base.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
    return base


def run_query(base: sqlite3.Connection, sql: str, *, limit: int, max_seconds: float = MAX_SECONDS) -> SandboxResult:
    """Executa uma única consulta de leitura e devolve até `limit` linhas."""
    tables: set[str] = set()

    def authorize(action: int, first: str | None, second: str | None, *_: Any) -> int:
        if action not in _ALLOWED or (
            action == sqlite3.SQLITE_FUNCTION and str(second).lower() in _FORBIDDEN_FUNCTIONS
        ):
            return sqlite3.SQLITE_DENY
        if action == sqlite3.SQLITE_READ and first:
            tables.add(first)
        return sqlite3.SQLITE_OK

    deadline = time.monotonic() + max_seconds
    base.set_authorizer(authorize)
    base.set_progress_handler(lambda: time.monotonic() > deadline, 1000)
    try:
        cursor = base.execute(sql)
        if cursor.description is None:
            raise SandboxError("A consulta precisa ser um SELECT.")
        rows = cursor.fetchmany(limit + 1)
    except (sqlite3.Error, sqlite3.Warning, ValueError, OverflowError) as exc:
        if isinstance(exc, SandboxError):
            raise
        raise SandboxError(str(exc)[:200]) from exc
    return SandboxResult(
        columns=tuple(column[0] for column in cursor.description),
        rows=tuple(rows[:limit]),
        truncated=len(rows) > limit,
        tables=frozenset(tables),
    )
