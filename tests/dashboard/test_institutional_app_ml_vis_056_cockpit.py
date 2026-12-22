from __future__ import annotations

import inspect
from datetime import UTC, datetime
from pathlib import Path

import pytest

import dashboard.institutional_app as institutional_app
from lotoia.database.database import GeneratedGame, GenerationEvent, create_database, get_session
from lotoia.governance.lei15_core_002_sovereign import resolve_core_002_batch_label


def test_central_ml_page_uses_cockpit_not_legacy_panel() -> None:
    source = inspect.getsource(institutional_app._render_central_ml_diagnostics_page)
    assert "render_ml_calibration_cockpit" in source
    assert "render_supervised_ml_operational_panel" not in source
    assert "Governança ML assistiva (referência institucional)" in source


@pytest.fixture
def sqlite_db_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "DATABASE_URL",
        "LOTOIA_DATABASE_URL",
        "LOTOIA_DATABASE_POOLER_URL",
        "DATABASE_PUBLIC_URL",
    ):
        monkeypatch.delenv(key, raising=False)


def _persist_calibrated_event(db_path: Path) -> int:
    create_database(db_path)
    batch_label = resolve_core_002_batch_label(15)
    with get_session(db_path) as session:
        event = GenerationEvent(
            first_name="institutional",
            whatsapp="",
            generated_games=[{"numbers": list(range(1, 16))}],
            context_json={
                "selected_quantity": 5,
                "ml_scored_games": 5,
                "calibration_applied": True,
                "calibration_diagnostics": {
                    "issues": [
                        {"tipo": "quase_repetidos_alto", "descricao": "Quase repetidos elevado"},
                        {"tipo": "dezena_subcoberta", "descricao": "Dezena 11 subcoberta"},
                    ],
                    "redundancy": {"cartoes_quase_repetidos": 80, "sobreposicao_media": 11.2},
                },
                "issues_detected": ["Quase repetidos elevado", "Dezena 11 subcoberta"],
                "calibration_actions_applied": ["penalidade_redundancia_media=1.200"],
                "diversity_score": 0.42,
                "selected_card_format": 15,
            },
            ml_enabled=1,
            seed=42,
            strategy="institutional_clean_hb",
            ranking_score=0.0,
            execution_time_ms=1.0,
            analysis_batch_label=batch_label,
            analysis_batch_type="LEI15_CORE_002_SOVEREIGN",
            analysis_batch_created_at=datetime.now(UTC),
        )
        session.add(event)
        session.flush()
        ge_id = int(event.id)
        session.add(
            GeneratedGame(
                generation_event_id=ge_id,
                target_contest=3712,
                origin="institutional",
                generation_mode="hb_baseline",
                game_index=1,
                numbers=list(range(1, 16)),
                profile_type="HYBRID",
                final_score={},
                quadra_score={},
                context_json={},
            )
        )
        session.commit()
    return ge_id
