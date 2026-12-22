"""M-OPS-064-FIX-01 — promoção conferível do lote calibrado N+1."""

from __future__ import annotations

from typing import Any

import pytest

import dashboard.institutional_app as institutional_app
from dashboard.institutional_build import BUILD_MARKER
from lotoia.operations.lot_operational_status import STATUS_NEEDS_CALIBRATION, STATUS_OFFICIALIZED


def _consumer_plan() -> dict[str, Any]:
    return {
        "calibration_plan_loaded_from_db": True,
        "calibration_plan_applied_to_generation": True,
        "calibration_plan_source_generation_event_id": 10,
        "calibration_trace_id": "trace-n1",
    }


def _promo_context(**overrides: Any) -> dict[str, Any]:
    base = {
        "generated_games_count": 20,
        "requested_count": 20,
        "persistence_supported": True,
        "persistence_blocked": False,
        "runtime_contract_broken": False,
        "hierarchy_delivery_blocked": False,
    }
    base.update(overrides)
    return base


def test_build_marker_v75() -> None:
    assert BUILD_MARKER == "institutional-adm-runtime-v83"


def test_n1_aprovado_in_analytical_history_loader(monkeypatch: pytest.MonkeyPatch) -> None:
    n1_generation: dict[str, Any] = {
        "generation_event_id": 201,
        "lot_operational_status": STATUS_OFFICIALIZED,
        "official_release_allowed": True,
        "is_active_reading": True,
        "seed": 1,
        "strategy": "institutional_clean_hb",
        "created_at": "2026-06-18T12:00:00",
        "batch_id": "n1-calibrated",
        "post_calibration_consumer_lot": True,
        "games": [{"game_index": 1, "numbers": list(range(1, 16)), "generation_context": {}}],
    }
    initial_generation: dict[str, Any] = {
        "generation_event_id": 200,
        "lot_operational_status": STATUS_NEEDS_CALIBRATION,
        "official_release_allowed": False,
        "is_active_reading": True,
        "games": [{"game_index": 1, "numbers": list(range(1, 16)), "generation_context": {}}],
    }
    monkeypatch.setattr(
        institutional_app,
        "_load_generation_history_light",
        lambda limit=25: [n1_generation, initial_generation],
    )
    monkeypatch.setattr(institutional_app, "_load_sovereign_generation_event_rows", lambda: [])
    rows = institutional_app._load_accumulated_analytical_rows_light(limit=10)
    generation_ids = {int(row.get("generation_event_id", 0) or 0) for row in rows}
    assert 201 in generation_ids
    assert 200 not in generation_ids


def test_n1_aprovado_in_official_conference_groups(monkeypatch: pytest.MonkeyPatch) -> None:
    sample_game = {"game_index": 1, "numbers": list(range(1, 16)), "generation_context": {}}
    groups = [
        {
            "generation_event_id": 301,
            "lot_operational_status": STATUS_OFFICIALIZED,
            "is_official_conference_eligible": True,
            "official_release_allowed": True,
            "post_calibration_consumer_lot": True,
            "context_json": {"lot_operational_status": STATUS_OFFICIALIZED, "official_release_allowed": True},
            "games": [sample_game],
        },
        {
            "generation_event_id": 300,
            "lot_operational_status": STATUS_NEEDS_CALIBRATION,
            "is_official_conference_eligible": False,
            "official_release_allowed": False,
            "games": [],
        },
    ]
    monkeypatch.setattr(institutional_app, "_load_persisted_generation_event_groups", lambda **_: groups)
    eligible = institutional_app._load_official_conference_generation_groups()
    ids = {int(group.get("generation_event_id", 0) or 0) for group in eligible}
    assert 301 in ids
    assert 300 not in ids
