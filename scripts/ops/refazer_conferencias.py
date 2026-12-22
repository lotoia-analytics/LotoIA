"""Refaz as conferencias gravadas com as dezenas de cada jogo gerado e o resultado oficial.

Uso: python scripts/ops/refazer_conferencias.py simular|aplicar

Antes de alterar, `aplicar` copia as conferencias atuais para as tabelas *_copia_20261222.
Nenhuma linha e apagada: as linhas existentes sao corrigidas e as que faltam sao incluidas.
Tudo ocorre em uma unica transacao, e repetir a execucao nao muda mais nada.
"""

from __future__ import annotations

import json
import os
import sys
from collections import Counter, defaultdict
from typing import Any

import psycopg

COPIES = {
    "reconciliation_runs_copia_20261222": "SELECT * FROM reconciliation_runs",
    "reconciliation_games_copia_20261222": "SELECT * FROM reconciliation_games",
    "generation_events_conferencia_copia_20261222": (
        "SELECT id, context_json->'checked_result_summary' AS checked_result_summary "
        "FROM generation_events WHERE context_json->'checked_result_summary' IS NOT NULL"
    ),
}
SUMMARY = "contest_id, prize_count, total_hits, best_hits, payload"


def check_game(numbers: list[int], official: list[int]) -> dict[str, Any]:
    matched = sorted(set(numbers) & set(official))
    hits = len(matched)
    return {
        "numbers": sorted(numbers),
        "hits": hits,
        "matched_numbers": matched,
        "prize_status": "premiado" if hits >= 11 else "nao_premiado",
        "prize_tier": f"faixa_{hits}" if hits >= 11 else "",
    }


def game_context(
    source: str, index: int, score: float, numbers: list[int], official: list[int]
) -> dict[str, Any]:
    if source == "official_result":
        return {"official_numbers": official}
    return {
        "source": source,
        "build_marker": "refazer_conferencias",
        "rank_original": index,
        "score_original": score,
        "missing_draw_numbers": sorted(set(official) - set(numbers)),
        "extra_numbers": sorted(set(numbers) - set(official)),
    }


def checked_summary(contest: int, hits: list[int]) -> dict[str, Any]:
    counts = Counter(hits)
    return {
        "best_hits": max(hits),
        "total_hits": sum(hits),
        "prize_count": sum(hit >= 11 for hit in hits),
        "contest_number": contest,
        "games_count": len(hits),
        "hit_distribution": {
            str(hit): counts[hit] for hit in sorted(counts, reverse=True)
        },
        **{f"count_{hit}_exact": counts[hit] for hit in range(11, 16)},
        "count_11_plus": sum(hit >= 11 for hit in hits),
    }


def redo(connection: psycopg.Connection, *, apply: bool) -> dict[str, int]:
    cur = connection.cursor()
    if apply:
        cur.execute(
            "LOCK TABLE reconciliation_runs, reconciliation_games IN SHARE ROW EXCLUSIVE MODE"
        )
        for table, select in COPIES.items():
            cur.execute(f"CREATE TABLE IF NOT EXISTS {table} AS {select}")

    official = {
        contest: [int(number) for number in numbers.split(",")]
        for contest, numbers in cur.execute(
            "SELECT contest_number, numbers FROM lotofacil_official_history WHERE is_valid = 1"
        )
    }
    generated: dict[int, dict[int, tuple[list[int], float]]] = defaultdict(dict)
    for event, index, numbers, score in cur.execute(
        "SELECT generation_event_id, game_index, numbers, final_score->>'final_score' "
        "FROM generated_games"
    ):
        generated[event][index] = (sorted(map(int, numbers)), float(score or 0))
    stored: dict[int, dict[int, tuple[Any, ...]]] = defaultdict(dict)
    for run, index, *row in cur.execute(
        "SELECT reconciliation_run_id, game_index, id, numbers, hits, matched_numbers, "
        "prize_status, prize_tier FROM reconciliation_games"
    ):
        stored[run][index] = tuple(row)
    runs = cur.execute(
        f"SELECT id, generation_event_id, lead_id, source, {SUMMARY} FROM reconciliation_runs ORDER BY id"
    ).fetchall()

    report: Counter[str] = Counter()
    for run, event, lead, source, contest, prizes, total, best, payload in runs:
        draw = official.get(contest)
        games = generated.get(event)
        if draw is None or len(set(draw)) != 15 or not games:
            report["conferencias_sem_dados"] += 1
            continue
        if set(stored[run]) - set(games):
            raise RuntimeError(f"conferencia {run} tem linhas sem jogo correspondente")
        report["conferencias"] += 1
        report["premios_antes"] += prizes
        hits: list[int] = []
        changed = False
        for index, (numbers, score) in sorted(games.items()):
            new = check_game(numbers, draw)
            hits.append(new["hits"])
            old = stored[run].get(index)
            if old and (sorted(old[1]), *old[2:]) == tuple(new.values()):
                continue
            changed = True
            report["linhas_corrigidas" if old else "linhas_incluidas"] += 1
            if not apply:
                continue
            values = (
                json.dumps(new["numbers"]),
                new["hits"],
                json.dumps(new["matched_numbers"]),
                new["prize_status"],
                new["prize_tier"],
                json.dumps(game_context(source, index, score, numbers, draw)),
            )
            if old:
                cur.execute(
                    "UPDATE reconciliation_games SET numbers=%s, hits=%s, matched_numbers=%s, "
                    "prize_status=%s, prize_tier=%s, context_json=%s WHERE id=%s",
                    (*values, old[0]),
                )
            else:
                cur.execute(
                    "INSERT INTO reconciliation_games (numbers, hits, matched_numbers, "
                    "prize_status, prize_tier, context_json, reconciliation_run_id, "
                    "generation_event_id, lead_id, contest_id, game_index) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (*values, run, event, lead, contest, index),
                )
        summary = checked_summary(contest, hits)
        report["premios_depois"] += summary["prize_count"]
        totals = (summary["prize_count"], summary["total_hits"], summary["best_hits"])
        if not changed and totals == (prizes, total, best):
            continue
        report["conferencias_corrigidas"] += 1
        if not apply:
            continue
        new_payload = {**(payload or {}), "contest_id": contest, "refeita": True}
        if "official_numbers" in new_payload:
            new_payload["official_numbers"] = draw
        for key in ("best_hits", "total_hits", "prize_count"):
            if key in new_payload:
                new_payload[key] = summary[key]
        cur.execute(
            "UPDATE reconciliation_runs SET prize_count=%s, total_hits=%s, best_hits=%s, "
            "payload=%s WHERE id=%s",
            (*totals, json.dumps(new_payload), run),
        )
        cur.execute(
            "UPDATE generation_events SET context_json = "
            "jsonb_set(context_json::jsonb, '{checked_result_summary}', %s::jsonb)::json "
            "WHERE id=%s AND context_json->'checked_result_summary' IS NOT NULL",
            (json.dumps(summary), event),
        )
    return dict(report)


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in ("simular", "aplicar"):
        print(__doc__)
        return 2
    apply = sys.argv[1] == "aplicar"
    url = os.environ["DATABASE_URL"].replace(
        "postgresql+psycopg://", "postgresql://", 1
    )
    with psycopg.connect(url) as connection:
        report = redo(connection, apply=apply)
        if not apply:
            connection.rollback()
    print(f"modo={sys.argv[1]}")
    for key, value in sorted(report.items()):
        print(f"{key}={value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
