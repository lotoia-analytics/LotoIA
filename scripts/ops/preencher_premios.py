"""Grava os premios dos concursos que ainda nao tem valor em lotofacil_official_history.

Uso: python scripts/ops/preencher_premios.py simular|aplicar

Os valores vem do espelho dos resultados, o mesmo usado todo dia pelo sistema, em uma unica consulta.
So entra concurso com as mesmas 15 dezenas do banco e com as cinco faixas. Premio ja gravado nao muda.
Tudo ocorre em uma unica transacao, e repetir a execucao nao muda mais nada.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from collections import Counter
from typing import Any

import psycopg

MIRROR_URL = "https://loteriascaixa-api.herokuapp.com/api/lotofacil"
TABLES = {"lotofacil_official_history": "numbers", "imported_contests": "dezenas"}


def fetch_mirror() -> list[dict[str, Any]]:
    request = urllib.request.Request(MIRROR_URL, headers={"Accept": "application/json", "User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.load(response)


def prize_tiers(contest: dict[str, Any]) -> list[dict[str, Any]] | None:
    """Faixas no formato da Caixa, ou None se faltar faixa ou valor de quem ganhou."""
    tiers = [
        {
            "descricaoFaixa": row.get("descricao"),
            "faixa": row.get("faixa"),
            "numeroDeGanhadores": row.get("ganhadores"),
            "valorPremio": row.get("valorPremio"),
        }
        for row in contest.get("premiacoes") or []
    ]
    if sorted(tier["faixa"] or 0 for tier in tiers) != [1, 2, 3, 4, 5]:
        return None
    if any(tier["numeroDeGanhadores"] is None or tier["valorPremio"] is None for tier in tiers):
        return None
    if any(tier["numeroDeGanhadores"] > 0 and tier["valorPremio"] <= 0 for tier in tiers):
        return None
    # Todo concurso paga a faixa de 11 acertos: sem ela, os valores ainda nao sairam.
    return tiers if all(tier["valorPremio"] > 0 for tier in tiers if tier["faixa"] == 5) else None


def fill_metadata(metadata: str | None, tiers: list[dict[str, Any]]) -> str | None:
    """O mesmo registro com os premios, ou None se ele ja tem algum valor."""
    data = json.loads(metadata or "{}")
    if any(float(row.get("valorPremio") or 0) > 0 for row in data.get("listaRateioPremio") or []):
        return None
    data["listaRateioPremio"] = tiers
    return json.dumps(data, ensure_ascii=False, sort_keys=True)


def fill(connection: psycopg.Connection, contests: list[dict[str, Any]], *, apply: bool) -> dict[str, int]:
    mirror = {int(contest["concurso"]): contest for contest in contests}
    report: Counter[str] = Counter()
    cur = connection.cursor()
    for table, column in TABLES.items():
        lock = " FOR UPDATE" if apply else ""
        rows = cur.execute(f"SELECT contest_number, {column}, metadata_json FROM {table}{lock}").fetchall()
        updates = []
        for number, numbers, metadata in rows:
            contest = mirror.get(number)
            tiers = prize_tiers(contest) if contest else None
            if tiers is None:
                report[f"{table}.sem_valor_no_espelho"] += 1
            elif {int(n) for n in numbers.replace(",", " ").split()} != {int(n) for n in contest["dezenas"]}:
                report[f"{table}.dezenas_diferentes"] += 1
            elif (filled := fill_metadata(metadata, tiers)) is None:
                report[f"{table}.ja_tinham"] += 1
            else:
                report[f"{table}.preenchidos"] += 1
                updates.append((filled, number))
        if apply:
            cur.executemany(f"UPDATE {table} SET metadata_json = %s WHERE contest_number = %s", updates)
    return dict(report)


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in ("simular", "aplicar"):
        print(__doc__)
        return 2
    apply = sys.argv[1] == "aplicar"
    contests = fetch_mirror()
    url = os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://", 1)
    with psycopg.connect(url) as connection:
        report = fill(connection, contests, apply=apply)
        if not apply:
            connection.rollback()
    print(f"modo={sys.argv[1]}")
    for key, value in sorted(report.items()):
        print(f"{key}={value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
