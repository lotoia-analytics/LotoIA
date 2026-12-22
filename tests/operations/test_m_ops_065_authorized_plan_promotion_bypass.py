"""M-OPS-065 — promoção cautelosa N+1 com plano autorizado consumido."""

from __future__ import annotations

from typing import Any


from dashboard.institutional_build import BUILD_MARKER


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
