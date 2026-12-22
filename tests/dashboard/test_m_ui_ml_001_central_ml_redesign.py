"""M-UI-ML-001 — Central ML redesenhada como central de decisão operacional."""

from __future__ import annotations


from dashboard.institutional_build import BUILD_MARKER, DEPRECATED_BUILD_MARKERS


MAIN_SECTIONS = (
    "Diagnóstico geral da saída",
    "Evidências e decisão",
    "Plano de calibração recomendado",
    "Comando supervisionado",
)

MOVED_TO_AUDIT_MARKERS = (
    "_render_ml_operational_hierarchy_card",
    "_render_structural_15d_pool_card",
    "_render_pre_final_pool_ml_card",
    "_render_authorized_plan_semantics_card",
    "_render_structural_policy_15d_card",
    "_render_agent_responsible_card",
    "_render_overlap_format_verdict",
    "_render_historical_hit_analytics_card",
    "_render_impact_card",
    "_render_result_card",
    "_render_technical_expanders",
)


def test_build_marker_v76() -> None:
    assert BUILD_MARKER == "institutional-adm-runtime-v83"
    assert BUILD_MARKER not in DEPRECATED_BUILD_MARKERS
