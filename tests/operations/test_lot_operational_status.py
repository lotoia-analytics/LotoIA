from __future__ import annotations

from dashboard.institutional_build import BUILD_MARKER
from lotoia.operations.lot_operational_status import GENERATION_ORIGIN_GENERATOR, MISSION_ID, build_lot_status_context


def test_build_marker_v44() -> None:
    assert BUILD_MARKER == "institutional-adm-runtime-v100"


def test_mission_id() -> None:
    assert MISSION_ID == "M-OPS-062"


def test_build_lot_status_context_persist_fields() -> None:
    """Lote do gerador sai liberado para conferência e histórico (ADR 053)."""
    payload = build_lot_status_context(
        generation_origin=GENERATION_ORIGIN_GENERATOR,
    )
    assert payload["lot_operational_status"] == "officialized"
    assert payload["lot_status_trace"]["mission_id"] == MISSION_ID
    assert payload["is_active_structural_reading"] is True
    assert payload["is_official_conference_eligible"] is True
    assert payload["is_analytical_history_eligible"] is True
