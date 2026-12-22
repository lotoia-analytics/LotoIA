from __future__ import annotations

from datetime import UTC, datetime

from lotoia.database.database import (
    GeneratedGame,
    GenerationEvent,
    ReconciliationGame,
    ReconciliationRun,
    create_database,
    get_session,
)
from lotoia.governance.batch_operational_scope import (
    OPERATIONAL_STATUS_CALIBRATION_SOURCE,
    OPERATIONAL_STATUS_PENDING,
    OPERATIONAL_STATUS_SUPERSEDED,
    is_active_reading_scope,
    is_conference_eligible_scope,
    list_excluded_batches_audit,
    mark_batch_superseded_by_calibration,
    summarize_active_reading_exclusions,
)
def _seed_generation_with_reconciliation(
    db_path,
    *,
    batch_id: str,
    operational_status: str = OPERATIONAL_STATUS_PENDING,
) -> int:
    numbers = list(range(1, 16))
    with get_session(db_path) as session:
        event = GenerationEvent(
            lead_id=None,
            first_name="institutional",
            whatsapp="",
            generated_games=[{"numbers": numbers}],
            context_json={
                "batch_id": batch_id,
                "operational_status": operational_status,
                "officialization_status": "not_officialized",
                "calibration_state": "none",
                "active_reading_scope": operational_status == OPERATIONAL_STATUS_PENDING,
            },
            ml_enabled=0,
            seed=42,
            strategy="institutional_clean_hb",
            ranking_score=0.0,
            execution_time_ms=0.0,
            analysis_batch_label="STRUCT_TEST_15D_001",
        )
        session.add(event)
        session.flush()
        event_id = int(event.id or 0)
        session.add(
            GeneratedGame(
                generation_event_id=event_id,
                lead_id=None,
                target_contest=3700,
                origin="institutional",
                generation_mode="hb_baseline",
                game_index=1,
                numbers=numbers,
                profile_type="recorrente",
                final_score={"final_score": 0.5},
                quadra_score={},
                context_json={"batch_id": batch_id, "operational_status": operational_status},
            )
        )
        run = ReconciliationRun(
            generation_event_id=event_id,
            contest_id=3700,
            prize_count=0,
            total_hits=14,
            best_hits=14,
            created_at=datetime.now(UTC),
            payload={},
        )
        session.add(run)
        session.flush()
        session.add(
            ReconciliationGame(
                reconciliation_run_id=run.id,
                generation_event_id=event_id,
                contest_id=3700,
                game_index=1,
                numbers=numbers,
                hits=14,
                matched_numbers=numbers,
                prize_status="nao_premiado",
                prize_tier="",
                context_json={},
            )
        )
        session.commit()
        return event_id


def test_mark_batch_superseded_persists_context_json_without_purge(tmp_path) -> None:
    db_path = tmp_path / "scope.db"
    create_database(db_path)
    batch_id = "batch-m061-superseded"
    _seed_generation_with_reconciliation(db_path, batch_id=batch_id)

    result = mark_batch_superseded_by_calibration(
        batch_id,
        db_path=db_path,
        reason="calibração aplicada",
        evidence={"classification": "REPROVADA"},
        authorized_plan={"policy_mode": "hybrid_15_towards_12_plus"},
        operator="operator@test",
    )

    assert result["active_reading_scope"] is False
    assert result["updated_generation_event_ids"]
    assert result["updated_game_rows"] == 1

    with get_session(db_path) as session:
        event = session.query(GenerationEvent).one()
        game = session.query(GeneratedGame).one()
        assert event.context_json["operational_status"] == OPERATIONAL_STATUS_SUPERSEDED
        assert game.context_json["operational_status"] == OPERATIONAL_STATUS_SUPERSEDED
        assert event.context_json["batch_operational_trace"]
        assert session.query(ReconciliationRun).count() == 1
        assert session.query(ReconciliationGame).count() == 1


def test_superseded_batch_excluded_from_active_reading_helpers(tmp_path) -> None:
    db_path = tmp_path / "scope2.db"
    create_database(db_path)
    batch_id = "batch-m061-inactive"
    _seed_generation_with_reconciliation(db_path, batch_id=batch_id)
    mark_batch_superseded_by_calibration(
        batch_id,
        db_path=db_path,
        reason="base de calibração",
        operator="operator@test",
        calibration_source_only=True,
    )

    with get_session(db_path) as session:
        event = session.query(GenerationEvent).one()
        context = dict(event.context_json or {})

    assert context["operational_status"] == OPERATIONAL_STATUS_CALIBRATION_SOURCE
    assert is_active_reading_scope(context) is False
    assert is_conference_eligible_scope(context) is False
    assert summarize_active_reading_exclusions(db_path)["excluded_batches_count"] == 1
    assert list_excluded_batches_audit(db_path)[0]["batch_id"] == batch_id
