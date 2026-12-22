"""A conferência usa as dezenas de cada jogo gerado, nunca um cartão fixo."""

from __future__ import annotations

from pathlib import Path

import pytest

from dashboard import institutional_app as admin_app
from lotoia.database.database import (
    GeneratedGame,
    GenerationEvent,
    LotofacilOfficialHistory,
    ReconciliationGame,
    ReconciliationRun,
    create_database,
    get_session,
)

GAME_A = [1, 3, 4, 6, 7, 8, 11, 12, 13, 17, 19, 20, 21, 22, 25]
GAME_B = [2, 3, 5, 6, 9, 11, 12, 13, 14, 15, 19, 21, 22, 23, 24]
OFFICIAL = [1, 3, 4, 6, 7, 8, 11, 12, 13, 17, 19, 20, 2, 5, 9]


def test_15d_games_are_checked_with_their_own_numbers() -> None:
    for game in (GAME_A, GAME_B):
        for payload in (
            {"numbers": game},
            {"numbers": game, "final_card_numbers": game},
        ):
            info = admin_app._select_conference_numbers(
                {**payload, "formato_cartao": 15}
            )
            assert info["conference_numbers"] == game


def test_bulk_reconciliation_counts_real_hits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "conferencia.db"
    create_database(db_path)
    monkeypatch.setattr(admin_app, "DB_PATH", db_path)
    with get_session(db_path) as session:
        session.add(
            LotofacilOfficialHistory(
                contest_number=3900,
                numbers=",".join(f"{n:02d}" for n in sorted(OFFICIAL)),
            )
        )
        event = GenerationEvent(
            seed=1,
            strategy="teste",
            generated_games=[],
            ml_enabled=0,
            ranking_score=0.0,
            execution_time_ms=0.0,
        )
        session.add(event)
        session.flush()
        for index, numbers in enumerate((GAME_A, GAME_B), start=1):
            session.add(
                GeneratedGame(
                    generation_event_id=event.id, game_index=index, numbers=numbers
                )
            )
        session.commit()

    result = admin_app._bulk_reconcile_pending_events()

    assert result["errors"] == []
    with get_session(db_path) as session:
        run = session.query(ReconciliationRun).one()
        hits = [
            row.hits
            for row in session.query(ReconciliationGame).order_by(
                ReconciliationGame.game_index
            )
        ]
    expected = [len(set(game) & set(OFFICIAL)) for game in (GAME_A, GAME_B)]
    assert hits == expected
    assert run.best_hits == max(expected) == 12
    assert run.prize_count == 1
