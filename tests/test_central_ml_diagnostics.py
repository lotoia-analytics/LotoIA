from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import inspect

from lotoia.database.database import (
    LotofacilOfficialHistory,
    ReconciliationGame,
    ReconciliationRun,
    create_database,
    get_engine,
)
OFFICIAL_15 = [1, 3, 5, 7, 9, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20]
NUCLEO = {1, 2, 3, 4, 9, 10, 11, 12, 13, 18, 20, 22, 23, 24, 25}


def _seed_official_history(session, contest_id: int = 3700) -> None:
    session.add(
        LotofacilOfficialHistory(
            contest_number=contest_id,
            draw_date=datetime.now(UTC).date().isoformat(),
            numbers=" ".join(f"{number:02d}" for number in OFFICIAL_15),
            source="test",
        )
    )


def _seed_reconciliation_run(
    session,
    *,
    contest_id: int = 3700,
    games: list[dict],
    run_suffix: int = 1,
) -> int:
    run = ReconciliationRun(
        generation_event_id=100 + run_suffix,
        contest_id=contest_id,
        prize_count=0,
        total_hits=sum(game["hits"] for game in games),
        best_hits=max(game["hits"] for game in games),
        created_at=datetime.now(UTC),
        payload={},
    )
    session.add(run)
    session.flush()
    for index, game in enumerate(games, start=1):
        numbers = list(game["numbers"])
        matched = sorted(set(numbers) & set(OFFICIAL_15))
        session.add(
            ReconciliationGame(
                reconciliation_run_id=run.id,
                generation_event_id=100 + run_suffix,
                contest_id=contest_id,
                game_index=index,
                numbers=numbers,
                hits=int(game["hits"]),
                matched_numbers=matched,
                prize_status="nao_premiado",
                prize_tier="",
                context_json={},
            )
        )
    session.commit()
    return int(run.id)


def _context_from_games(games: list[dict], run_id: int = 42, contest_id: int = 3704, generation_event_id: int = 492) -> dict:
    enriched_games = []
    for index, game in enumerate(games, start=1):
        enriched_games.append(
            {
                **game,
                "game_index": index,
                "generation_event_id": generation_event_id,
                "contest_id": contest_id,
            }
        )
    return {
        "available": True,
        "reconciliation_run_id": run_id,
        "contest_id": contest_id,
        "generation_event_id": generation_event_id,
        "resultado_oficial": OFFICIAL_15,
        "games": enriched_games,
    }


def _sample_leakage_evidence() -> dict:
    return {
        "leakage_table": [
            {
                "dezena": "06",
                "frequencia_vazamento": 2,
                "percentual_vazamento": 100.0,
                "sample_size": 2,
                "reconciliation_run_id": 99,
            }
        ],
        "drilldown_per_dezena": {
            "06": [
                {
                    "dezena": "06",
                    "jogo_id": 1,
                    "generation_event_id": 1,
                    "reconciliation_run_id": 99,
                    "concurso_analisado": 3700,
                    "cartao_final": "06 18",
                    "resultado_oficial": "18 20",
                    "hits": 1,
                    "sobra_real": "06",
                    "vazou": True,
                }
            ]
        },
    }


def test_ml_diagnostic_decisions_table_created(tmp_path) -> None:
    db_path = tmp_path / "ml_diag.db"
    create_database(db_path)
    inspector = inspect(get_engine(db_path))
    assert "ml_diagnostic_decisions" in inspector.get_table_names()
    columns = {column["name"] for column in inspector.get_columns("ml_diagnostic_decisions")}
    assert {
        "id",
        "alert_type",
        "dezena",
        "ml_proposal",
        "adm_decision",
        "adm_reason",
        "verdict_type",
        "status",
        "verdict_reason",
        "missing_evidence",
        "adr_candidate",
        "reconciliation_run_id",
        "created_at",
        "decided_at",
    } <= columns


def _seed_many_runs(session, count: int) -> int:
    leak_card = sorted([1, 3, 5, 7, 9, 11, 12, 13, 14, 15, 16, 17, 18, 19, 6])
    games = [{"numbers": leak_card, "hits": 14}] * 3
    last_run_id = 0
    for suffix in range(1, count + 1):
        last_run_id = _seed_reconciliation_run(session, games=games, run_suffix=suffix)
    return last_run_id
