"""Status operacional de lote — M-OPS-062."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Mapping, Sequence

MISSION_ID = "M-OPS-062"



STATUS_PENDING_STRUCTURAL_REVIEW = "pending_structural_review"
STATUS_APPROVED_FOR_OFFICIALIZATION = "approved_for_officialization"
STATUS_OFFICIALIZED = "officialized"
STATUS_APPROVED_WITH_WARNING = "approved_with_warning"
STATUS_NEEDS_CALIBRATION = "needs_calibration"
STATUS_CALIBRATION_AUTHORIZED = "calibration_authorized"
STATUS_CALIBRATION_APPLIED = "calibration_applied"
STATUS_CALIBRATION_SOURCE_ONLY = "calibration_source_only"
STATUS_REJECTED = "rejected"
STATUS_BLOCKED_FOR_OFFICIALIZATION = "blocked_for_officialization"
STATUS_SUPERSEDED_BY_CALIBRATION = "superseded_by_calibration"
STATUS_NOT_OFFICIALIZED = "not_officialized"

PERSIST_TIME_INACTIVE_COVERAGE_STATUSES: frozenset[str] = frozenset(
    {
        STATUS_REJECTED,
        STATUS_BLOCKED_FOR_OFFICIALIZATION,
        STATUS_CALIBRATION_APPLIED,
    }
)

GENERATION_ORIGIN_GENERATOR = "generator"
GENERATION_ORIGIN_SIMULATION = "simulation"

ACTIVE_STRUCTURAL_READING_STATUSES: frozenset[str] = frozenset(
    {
        STATUS_PENDING_STRUCTURAL_REVIEW,
        STATUS_NEEDS_CALIBRATION,
        STATUS_CALIBRATION_AUTHORIZED,
        STATUS_APPROVED_FOR_OFFICIALIZATION,
        STATUS_OFFICIALIZED,
        STATUS_APPROVED_WITH_WARNING,
    }
)

OFFICIAL_CONFERENCE_STATUSES: frozenset[str] = frozenset(
    {
        STATUS_PENDING_STRUCTURAL_REVIEW,  # M-SENSOR-001: conferência observacional sempre liberada
        STATUS_APPROVED_FOR_OFFICIALIZATION,
        STATUS_OFFICIALIZED,
        STATUS_APPROVED_WITH_WARNING,
    }
)

ANALYTICAL_HISTORY_STATUSES: frozenset[str] = frozenset(
    {
        STATUS_APPROVED_FOR_OFFICIALIZATION,
        STATUS_OFFICIALIZED,
        STATUS_APPROVED_WITH_WARNING,
    }
)

INACTIVE_AUDIT_ONLY_STATUSES: frozenset[str] = frozenset(
    {
        STATUS_REJECTED,
        STATUS_BLOCKED_FOR_OFFICIALIZATION,
        STATUS_CALIBRATION_SOURCE_ONLY,
        STATUS_SUPERSEDED_BY_CALIBRATION,
        STATUS_NOT_OFFICIALIZED,
        STATUS_CALIBRATION_APPLIED,
    }
)

_STATUS_RESOLUTION_KEYS: tuple[str, ...] = (
    "lot_operational_status",
    "post_calibration_promotion_status",
    "operational_status",
    "officialization_status",
    "conference_status",
)


def _merge_context_payload(context: Mapping[str, Any] | None) -> dict[str, Any]:
    if not isinstance(context, Mapping):
        return {}
    nested = context.get("context_json")
    if isinstance(nested, Mapping):
        return {**dict(nested), **dict(context)}
    return dict(context)


def _resolve_status_from_context(context: Mapping[str, Any] | None) -> str:
    payload = _merge_context_payload(context)
    for key in _STATUS_RESOLUTION_KEYS:
        status = str(payload.get(key) or "").strip().lower()
        if status:
            return status
    trace = payload.get("lot_status_trace")
    if isinstance(trace, Mapping):
        return str(trace.get("lot_operational_status") or "").strip().lower()
    return ""


def is_active_structural_reading_status(status: str) -> bool:
    return str(status or "").strip().lower() in ACTIVE_STRUCTURAL_READING_STATUSES


def is_official_conference_eligible(context: Mapping[str, Any] | None) -> bool:
    if not isinstance(context, Mapping):
        return True
    status = _resolve_status_from_context(context)
    if status:
        return status in OFFICIAL_CONFERENCE_STATUSES
    return True


def is_observational_conference(context: Mapping[str, Any] | None) -> bool:
    """True se o lote ainda aguarda revisão, mas já pode ser conferido."""
    if not isinstance(context, Mapping):
        return False
    status = _resolve_status_from_context(context)
    return status == STATUS_PENDING_STRUCTURAL_REVIEW


def is_analytical_history_eligible(context: Mapping[str, Any] | None) -> bool:
    if not isinstance(context, Mapping):
        return True
    status = _resolve_status_from_context(context)
    if status:
        return status in ANALYTICAL_HISTORY_STATUSES
    return True


def should_defer_generator_persist_verdict_for_coverage(
    context: Mapping[str, Any] | None,
) -> bool:
    """Lotes antigos gravados com veredito do ML e ainda não revisados na Cobertura."""
    if not isinstance(context, Mapping):
        return False
    origin = (
        str(context.get("generation_origin") or GENERATION_ORIGIN_GENERATOR)
        .strip()
        .lower()
    )
    if origin != GENERATION_ORIGIN_GENERATOR:
        return False
    if context.get("simulation_mode"):
        return False
    if context.get("structural_coverage_review_completed"):
        return False
    if (
        context.get("active_reading_scope") is False
        and str(context.get("excluded_from_active_reading_reason") or "").strip()
    ):
        return False
    lot_status = extract_lot_operational_status(context)
    if lot_status not in PERSIST_TIME_INACTIVE_COVERAGE_STATUSES:
        return False
    return bool(str(context.get("ml_verdict") or "").strip())


def build_lot_status_context(
    *,
    generation_origin: str = GENERATION_ORIGIN_GENERATOR,
    simulation_mode: bool = False,
) -> dict[str, Any]:
    """Status do lote na gravação: o do gerador já sai liberado para conferência."""
    origin = str(generation_origin or GENERATION_ORIGIN_GENERATOR).strip().lower()
    is_simulation = bool(simulation_mode) or origin == GENERATION_ORIGIN_SIMULATION
    lot_status = (
        STATUS_PENDING_STRUCTURAL_REVIEW if is_simulation else STATUS_OFFICIALIZED
    )
    return {
        "lot_operational_status": lot_status,
        "lot_operational_status_mission_id": MISSION_ID,
        "generation_origin": origin,
        "lot_status_trace": {
            "mission_id": MISSION_ID,
            "lot_operational_status": lot_status,
            "generation_origin": origin,
            "simulation_mode": is_simulation,
            "resolved_at": datetime.now(UTC).isoformat(),
        },
        "is_active_structural_reading": True,
        "is_official_conference_eligible": True,
        "is_analytical_history_eligible": lot_status in ANALYTICAL_HISTORY_STATUSES,
        "official_release_allowed": True,
    }


def extract_lot_operational_status(context: Mapping[str, Any] | None) -> str:
    if not isinstance(context, Mapping):
        return ""
    return (
        _resolve_status_from_context(context)
        or str(context.get("lot_operational_status") or "").strip().lower()
    )


def filter_event_ids_for_active_structural_reading(
    event_contexts: Sequence[tuple[int, Mapping[str, Any]]],
) -> list[int]:
    """Filtra generation_event_ids elegíveis para leitura ativa da Cobertura Estrutural."""
    active_ids: list[int] = []
    for event_id, context in event_contexts:
        if int(event_id) <= 0:
            continue
        status = extract_lot_operational_status(context)
        if not status:
            active_ids.append(int(event_id))
            continue
        if is_active_structural_reading_status(status):
            active_ids.append(int(event_id))
    return active_ids
