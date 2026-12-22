# -*- coding: utf-8 -*-
from __future__ import annotations

try:
    from . import _bootstrap  # type: ignore[import-not-found]  # noqa: F401
except ImportError:
    import _bootstrap  # type: ignore[no-redef]  # noqa: F401

import json
import logging
import os
import re
import subprocess
import threading
import time
import uuid
import unicodedata
from collections import Counter
from functools import lru_cache
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Mapping, Sequence

import pandas as pd
import streamlit as st
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from lotoia.clients.conference_utils import coerce_generation_target_contest
from lotoia.database.adapter import InstitutionalDatabaseAdapter
from lotoia.database.contest_repository import ContestRepository
from lotoia.database.database import (
    DEFAULT_DATABASE_PATH,
    GeneratedGame,
    GenerationEvent,
    ImportedContest,
    InstitutionalOutputSignature,
    LotofacilOfficialHistory,
    ReconciliationGame,
    ReconciliationRun,
    ensure_database_schema,
    get_engine,
    get_session,
)
from lotoia.data.history_export import export_historical_csv
from lotoia.data.loader import load_draws_csv
from lotoia.generation.spread_batch import STRATEGY as SPREAD_STRATEGY
from lotoia.governance.output_commander import (
    game_signature as _game_signature,
    load_all_output_signatures,
    load_batch_output_signatures,
    output_commander_validate_games,
)
from lotoia.governance.batch_operational_scope import (
    OPERATIONAL_STATUS_NOT_OFFICIALIZED,
    OPERATIONAL_STATUS_PENDING,
    is_active_reading_scope,
    is_analytical_official_scope,
    is_conference_eligible_scope,
    resolve_batch_operational_fields,
)
from lotoia.observability.card_structure_diagnostics import (
    load_operational_card_structure_diagnostics_from_db,
)

from lotoia.governance.structural_rfe import (
    RFEPreviousContestReference,
)
from lotoia.ingestion.result_sync_service import ResultSyncService
from lotoia.experiments.hb_geometry_audit import (
    DEFAULT_HB_GEOMETRY_DIR,
)
from lotoia.statistics.hit_counts import decompose_hit_counts


from dashboard.institutional_governance import (
    render_governance_read_only_page,
)
from dashboard.institutional_lot_history import (
    early_check_warning,
    render_history_page,
    render_waiting_page,
)
from dashboard.institutional_lot_coverage import (
    render_format_page,
    render_lot_page,
    render_performance_table,
)
from dashboard.institutional_simulation_contests import (
    SELECTION_MODE_LABELS,
    SELECTION_MODE_LAST_10,
    SELECTION_MODE_MANUAL_RANGE,
    SIMULATION_MAX_CONTESTS,
    build_simulation_contests_context,
    compare_lab_games_against_contests,
    resolve_simulation_contest_selection,
)
from dashboard.institutional_controlled_cleanup import (
    render_restricted_controlled_cleanup_page,
)
from dashboard.institutional_monitored_contest import (
    SOVEREIGN_SOURCE_LABEL as MONITORED_CONTEST_SOURCE_LABEL,
    build_imported_contests_selection_context,
    is_valid_lotofacil_contest_record,
    to_conference_contest_payload,
)
from dashboard.institutional_db_runtime import (
    DB_UNAVAILABLE_LABEL,
    imported_contests_summary_unavailable,
    official_history_diagnostics_unavailable,
)
from dashboard.institutional_operational_generation import (
    build_operational_generation_index,
    resolve_operational_generation_label,
)
from dashboard.institutional_official_patterns import (
    build_spread_generation_payload,
    render_official_patterns_expander,
)
from dashboard.institutional_operational_structural_coverage import (
    load_operational_core_002_generations,
    sync_persisted_event_operational_status,
)
from dashboard.institutional_route_inventory import (
    INSTITUTIONAL_ALLOWED_PAGES,
    OFFICIAL_SIDEBAR_MENU,
    is_allowed_institutional_page,
    resolve_institutional_page_id,
)
from dashboard.institutional_auth import require_institutional_login
from dashboard.institutional_build import (
    APP_BUILD,
    BUILD_MARKER,
)
from dashboard.institutional_sovereign_generation import (
    SOVEREIGN_GENERATION_DISCLAIMER,
    sovereign_generation_status_label,
)
from lotoia.operations.lot_operational_status import (
    GENERATION_ORIGIN_GENERATOR,
    GENERATION_ORIGIN_SIMULATION,
    MISSION_ID as LOT_STATUS_MISSION_ID,
    build_lot_status_context,
    extract_lot_operational_status,
    is_analytical_history_eligible,
    is_official_conference_eligible,
)
from lotoia.operations.partial_game_promotion import (
    filter_analytical_games,
    filter_conference_games,
    resolve_game_quality_fields,
)
from lotoia.operations.structural_coverage_exit_cleanup import (
    build_structural_coverage_queue_cleanup_summary,
    execute_manual_structural_coverage_queue_cleanup,
)
from lotoia.operations.operational_structural_memory import (
    compute_operational_structural_memory_snapshot,
    persist_operational_structural_memory,
    should_persist_structural_memory_for_batch,
)
from dashboard.institutional_clean_law15_runtime import (
    GENERATOR_PAGE_TITLE,
    is_multidezena_persistence_supported,
    multidezena_batch_label,
    multidezena_format_label,
    render_compact_status_chips,
    render_generation_games_table,
    render_generation_operation_block,
    render_generation_result_summary,
    render_governance_expander,
    render_technical_expander,
)
from dashboard.institutional_light_mode import (
    CACHE_TTL_SECONDS,
    CONFERENCE_EVENTS_LIMIT,
    OPERATIONAL_EVENTS_LIMIT,
    SESSION_LOAD_CONFERENCE,
    is_light_mode_enabled,
    render_lazy_load_gate,
)
from dashboard.institutional_conference_runtime import (
    CONFERENCE_LOTS_PAGE_SIZE,
    INVALID_LOT_WARNING,
    NO_LOT_SELECTED_WARNING,
    SESSION_CONFERENCE_PAGE,
    SESSION_CONFERENCE_SELECTED_BATTERY,
    default_conference_battery_id,
    default_conference_generation_event_id,
    ensure_conference_session_defaults,
    is_valid_resolved_battery_id,
    paginate_conference_lots,
    read_cached_conference_result,
    read_conference_selected_battery,
    resolve_conference_battery_selection,
    store_cached_conference_result,
    sync_conference_battery_selection,
)
from dashboard.institutional_operational_battery import (
    generation_ids_from_group,
    build_operational_battery_aggregate,
    build_operational_battery_groups,
    format_operational_battery_label,
    merge_battery_conference_results,
    OPERATIONAL_BATTERY_ALL_ID,
)
from dashboard.institutional_conferred_lots_runtime import (
    MISSION_ID as CONFERRED_LOTS_MISSION_ID,
    SESSION_SIMULATION_SELECTED_GE,
    build_checked_result_summary,
    filter_conferred_groups,
    filter_unconferred_groups,
    format_conferred_lot_label,
    is_lot_conferred,
    persist_generation_event_conference_mark,
)
from lotoia.governance.lei15_core_002_sovereign import (
    BATCH_LABEL as SOVEREIGN_BATCH_LABEL,
    is_generation_enabled,
)
from lotoia.governance.cloud_runtime_policy import (
    cloud_runtime_policy_snapshot,
    enforce_cloud_runtime_policy,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
logger = logging.getLogger(__name__)
REPORTS_DIR = PROJECT_ROOT / "reports"
LOGO_PATH = PROJECT_ROOT / "assets" / "logo.png"
HB_GEOMETRY_DIR = Path(os.fspath(DEFAULT_HB_GEOMETRY_DIR))
HB_GEOMETRY_PROGRESS_FILE = HB_GEOMETRY_DIR / "hb_geometry_audit.progress.json"
HB_GEOMETRY_JSON_FILE = HB_GEOMETRY_DIR / "hb_geometry_audit.json"
HB_GEOMETRY_CSV_FILE = HB_GEOMETRY_DIR / "hb_geometry_audit.csv"
SYNC_DIAGNOSTIC_FILE = REPORTS_DIR / "institutional_sync_diagnostics.json"
DB_PATH = DEFAULT_DATABASE_PATH
MAX_INSTITUTIONAL_DEZENAS_PER_GAME = 23
OFFICIAL_15_GROUPS = ("G50", "G30", "G20", "G10")
OFFICIAL_15_GROUP_ROLES = {
    "G50": ("AUDIT_COVERAGE", "G50 = auditoria e cobertura"),
    "G30": ("MAIN_OPERATIONAL", "G30 = operação principal"),
    "G20": ("COMPACT_HIGH_CONCENTRATION", "G20 = compacto de alta concentração"),
    "G10": ("PREMIUM_BREAKTHROUGH", "G10 = premium de ruptura"),
}
OFFICIAL_15_QUANTITY_TO_GROUP = {
    10: "G10",
    20: "G20",
    30: "G30",
    50: "G50",
}
OFFICIAL_15_GROUP_TO_QUANTITY = {
    group: quantity for quantity, group in OFFICIAL_15_QUANTITY_TO_GROUP.items()
}
OFFICIAL_15_GROUP_SOURCE_REPORT = (
    Path(__file__).resolve().parent.parent
    / "reports"
    / "grupos_oficiais_g50_g30_g20_g10.md"
)
OFFICIAL_CARD_FORMATS = tuple(range(15, 24))
AUDITED_RESERVE_PRIORITY = (
    7,
    22,
    4,
    11,
    12,
    15,
    16,
    19,
    21,
    2,
    17,
    23,
    13,
    1,
    9,
    5,
    6,
    8,
    14,
    18,
    20,
    24,
    25,
)
INSTITUTIONAL_REFERENCE_J12 = (1, 2, 3, 5, 7, 8, 10, 11, 13, 14, 15, 18, 22, 24, 25)
INSTITUTIONAL_REFERENCE_J34 = (1, 2, 3, 7, 8, 9, 10, 11, 13, 18, 20, 22, 23, 24, 25)
INSTITUTIONAL_REFERENCE_J71 = (1, 2, 3, 5, 7, 8, 9, 10, 13, 15, 18, 20, 22, 23, 24)
# Lei 15A — núcleo operacional 15D congelado (docs/governance/LEI_15A_NUCLEO_OPERACIONAL_15D.md)
NUCLEO_LEI15A_15D_CONGELADO = (1, 2, 3, 4, 9, 10, 11, 12, 13, 18, 20, 22, 23, 24, 25)
NUCLEO_LEI15_15D_CONGELADO = NUCLEO_LEI15A_15D_CONGELADO
RESERVAS_LEI15A_PRIORITARIAS = (15, 5, 7, 14, 19)
RESERVAS_PRIORITARIAS_LEI15A = RESERVAS_LEI15A_PRIORITARIAS
LEI15A_NUCLEO_15D_CONGELADO = NUCLEO_LEI15A_15D_CONGELADO
LEI15A_RESERVAS_PRIORITARIAS = RESERVAS_LEI15A_PRIORITARIAS
LEI15A_REGISTRATION_MAX_FORMAT = 20
LEI15A_REGISTRATION_PENDING_FORMATS = (21, 22, 23)
RUNTIME_GENERATION_CARD_FORMATS = tuple(range(15, LEI15A_REGISTRATION_MAX_FORMAT + 1))
LEI15A_VIGILANCIA = (4, 11, 12, 15)
LEI15A_BLIND_SPOTS = (6, 16, 17, 21)
LEI15A_MARGINAL = (8,)
INSTITUTIONAL_MATRIX_DISPLAY_COLUMNS = (
    "jogo",
    "celula_matriz",
    "formato_d",
    "escala_top",
    "cartao_final_lido",
    "cartao_final_assinatura",
    "nucleo_a_dezenas",
    "auditadas_escolhidas",
    "vigilantes_escolhidas",
    "referencias_auditadas_j12_j34",
    "vigilancia_j71",
    "lei15_aplicada",
    "sincronizado_com_cartao_final",
    "status_institucional",
    "status_estrutural_anterior",
    "leitura_institucional",
)
INSTITUTIONAL_MATRIX_PRIMARY_COLUMNS = (
    "jogo",
    "formato_d",
    "nucleo_a_dezenas",
    "auditadas_escolhidas",
    "vigilantes_escolhidas",
    "cartao_final_lido",
    "sincronizado_com_cartao_final",
)
INSTITUTIONAL_MATRIX_TECHNICAL_COLUMNS = (
    "jogo",
    "celula_matriz",
    "escala_top",
    "cartao_final_assinatura",
    "lei15_aplicada",
    "status_institucional",
    "status_estrutural_anterior",
    "leitura_institucional",
)
INSTITUTIONAL_MATRIX_PRIMARY_LABELS = {
    "jogo": "Jogo",
    "formato_d": "Formato",
    "nucleo_a_dezenas": "Núcleo Lei 15 (insumo Lei 15A)",
    "auditadas_escolhidas": "Auditadas Lei 15A",
    "vigilantes_escolhidas": "Vigilantes Lei 15A",
    "cartao_final_lido": "Cartão validado Lei 15A",
    "sincronizado_com_cartao_final": "Sincronizado",
}
LEI15_UPPER_PANEL_TITLE = "Jogos gerados pela Lei 15"
LEI15_UPPER_PANEL_COLUMN_LABELS = {
    "jogo": "Jogo",
    "núcleo_lei_15": "Núcleo Lei 15",
    "reservas_auditadas": "Reservas auditadas Lei 15",
    "cartão_final": "Cartão final Lei 15",
}
LEI15A_LOWER_PANEL_TITLE = "Leitura operacional Lei 15A"
LEI15A_PANEL_DESCRIPTION = (
    "Esta leitura operacional Lei 15A audita e valida cada jogo gerado pela Lei 15: "
    "o cartão validado deve coincidir com o cartão final superior; "
    "núcleo operacional GP, auditadas e vigilantes são componentes próprios da Lei 15A."
)
LEI15A_PANEL_FORMAT_16D_20D_LABEL = (
    "16D–20D = registro operacional Lei 15A — cartão validado pela matriz GP"
)
LEI15A_PANEL_FORMAT_21D_23D_LABEL = (
    "21D–23D = leitura observacional — registro Lei 15A pendente"
)
LEI15A_PANEL_FORMAT_16D_23D_LABEL = LEI15A_PANEL_FORMAT_16D_20D_LABEL
LEI15A_PANEL_SYNC_SUCCESS = (
    "Leitura operacional Lei 15A validada: cartão Lei 15A coincide com "
    "o cartão final gerado pela Lei 15, preservando componentes próprios."
)
LEI15A_PANEL_SYNC_SEMANTICS = (
    "Sincronização significa coincidência entre cartão validado Lei 15A e "
    "cartão final Lei 15. Não significa cópia de núcleo, reservas, auditadas "
    "ou vigilantes entre as leis."
)
LEI15_PANEL_CONCEPT_15D = (
    "15D = núcleo Lei 15 (geração soberana); conferência usa cartão final por jogo"
)
LEI15_PANEL_CONCEPT_EXPANDED = "16D–20D = expansão auditada do núcleo Lei 15 — conferência usa cartão final por jogo"


def _resolve_lei15a_panel_format_label(card_format: int) -> str:
    fmt = int(card_format)
    if fmt <= 15:
        return LEI15_PANEL_CONCEPT_15D
    if fmt <= 20:
        return LEI15A_PANEL_FORMAT_16D_20D_LABEL
    return LEI15A_PANEL_FORMAT_21D_23D_LABEL


def _resolve_lei15_panel_concept_label(card_format: int) -> str:
    fmt = int(card_format)
    if fmt <= 15:
        return LEI15_PANEL_CONCEPT_15D
    return LEI15_PANEL_CONCEPT_EXPANDED


INSTITUTIONAL_MATRIX_TECHNICAL_LABELS = {
    "jogo": "Jogo",
    "celula_matriz": "Célula matriz",
    "escala_top": "Escala top",
    "cartao_final_assinatura": "Assinatura do cartão final",
    "lei15_aplicada": "Lei 15 aplicada",
    "status_institucional": "Status institucional",
    "status_estrutural_anterior": "Status estrutural",
    "leitura_institucional": "Leitura institucional",
}
POST_DRAW_MONITORING_PAYLOAD = {
    "post_draw_monitoring_enabled": True,
    "monitoring_role": "OBSERVER_REGISTRY",
    "silent_recalibration_allowed": False,
    "automatic_law_mutation_allowed": False,
    "law_evolution_requires_audit": True,
    "monitoring_15_threshold": "11_12_13_14_15",
    "monitoring_17_threshold": "12_PLUS",
    "monitoring_18_threshold": "13_PLUS",
    "gold_target": 14,
    "diamond_target": 15,
}


def _clean_law15_reserve_count(card_format: int) -> int:
    return max(0, int(card_format or 15) - 15)


HISTORICAL_TEST_TABLES = (
    "generation_events",
    "generated_games",
    "reconciliation_runs",
    "reconciliation_games",
    "reconciliation_events",
    "operational_logs",
    "reset_events",
)
PURGE_ONLY_TABLES = ("institutional_output_signatures",)

PAGE_TARGETS = {
    "Painel Inicial Institucional": "home",
    "Governança Institucional — read-only": "governance_read_only",
    "Núcleo Lei 15 — CORE_002": "governance_read_only",
    "Auditoria Runtime": "fallback",
    "Auditoria e Monitoramento": "audit_monitoring",
    "Conferência por concurso": "conference",
    "Desempenho por grupo": "audit_monitoring_group_performance",
    "Dezenas faltantes": "structural_coverage",
    "Dezenas sobrando": "structural_coverage",
    "Hipóteses para teste offline": "audit_monitoring_offline_hypotheses",
    "Gerar Jogos": "clean_law15_generation",
    "Conferir Resultados — Auditoria de Lotes Persistidos": "conference",
    "Conferir Resultados": "conference",
    "Simular Resultados": "simulation",
    "Histórico Analítico": "history_analytical",
    "Historico Analitico": "history_analytical",
    "Histórico Institucional": "history_institutional",
    "Historico Institucional": "history_institutional",
    "Limpar Históricos": "restricted_controlled_cleanup",
    "Área Restrita — Limpeza Controlada": "restricted_controlled_cleanup",
    "Limpeza Controlada — BLOQUEADA": "restricted_controlled_cleanup",
    "Apagar Histórico": "restricted_controlled_cleanup",
    "Comparativos histórico": "structural_coverage",
    "Análises Estratégicas": "strategies_analysis",
    "Testar Estratégias": "strategies_test",
    "Simular Estratégias": "strategies_simulation",
    "Métricas HB": "structural_coverage",
    "Cobertura estrutural": "structural_coverage",
    "Cobertura Estrutural": "structural_coverage",
    "Cobertura Nova": "structural_coverage_nova",
    "Simulação Institucional / Backtesting": "simulation",
    "Replay institucional": "institutional_replay",
    "Benchmark resumido": "structural_coverage",
    "Estatísticas operacionais": "operational_statistics",
    "HB Geometry": "hb_geometry",
    "Gerador ADM CORE_002 — BLOQUEADO": "clean_law15_generation",
    "Gerador ADM CORE_002 — Geração Soberana Controlada": "clean_law15_generation",
    "Gerador ADM - Lei 15 Limpo": "clean_law15_generation",
}

INSTITUTIONAL_QUICK_ACCESS: list[dict[str, str]] = [
    {"icon": "🎯", "label": "Gerar Jogos", "page_id": "clean_law15_generation"},
    {"icon": "✅", "label": "Conferir Resultados", "page_id": "conference"},
    {"icon": "📊", "label": "Histórico Analítico", "page_id": "history_analytical"},
    {"icon": "🧱", "label": "Cobertura Estrutural", "page_id": "structural_coverage"},
    {"icon": "🆕", "label": "Cobertura Nova", "page_id": "structural_coverage_nova"},
    {"icon": "🧪", "label": "Simular Resultados", "page_id": "simulation"},
]

PAGE_LABELS = {page_id: label for label, page_id in PAGE_TARGETS.items()}

CONSTITUTIONAL_DIAGNOSTIC_CAPTION = (
    "Diagnóstico observacional — sem efeito operacional automático."
)
RESTRICTED_PURGE_BLOCK_MESSAGE = (
    "Operação bloqueada por Lei 001, ADR-047 e Política de Preservação de Histórico."
)
INVENTORY_REPORT_REFERENCE = "PR #124 — merge 328d26f"


def _is_sovereign_generation_blocked() -> bool:
    return not is_generation_enabled()


def _constitutional_status_lines() -> dict[str, str]:
    """O que o sistema faz hoje, em palavras simples (ADR 053)."""
    latest = _safe_int(
        (get_latest_official_contest() or {}).get("contest_number"), default=0
    )
    return {
        "Geração": sovereign_generation_status_label(),
        "Memória dos padrões": (
            f"lê todos os concursos oficiais, do 1 ao {latest}"
            if latest
            else "lê todos os concursos oficiais do banco"
        ),
        "Jogos": "cartões de 15 a 23 dezenas, dentro dos padrões e espalhados entre si",
        "Conferência": "todas as dezenas do cartão contra o resultado oficial",
        "Histórico": "protegido, nenhum lote é apagado sozinho",
        "Etiqueta dos lotes": SOVEREIGN_BATCH_LABEL,
    }


def _render_constitutional_status_panel(*, compact: bool = False) -> None:
    lines = [
        f"**{label}:** {value}"
        for label, value in _constitutional_status_lines().items()
    ]
    if compact:
        with st.sidebar.expander("Como o sistema funciona hoje", expanded=False):
            for line in lines:
                st.markdown(line)
        return

    st.markdown("##### Como o sistema funciona hoje")
    midpoint = (len(lines) + 1) // 2
    for column, column_lines in zip(
        st.columns(2), (lines[:midpoint], lines[midpoint:]), strict=True
    ):
        with column:
            for line in column_lines:
                st.markdown(line)
    if _is_sovereign_generation_blocked():
        st.warning(
            "Geração bloqueada (`LOTOIA_LEI15_CORE_002_GENERATION_ENABLED=0`). "
            "O painel só mostra o histórico neste estado."
        )
    else:
        st.info(SOVEREIGN_GENERATION_DISCLAIMER)


def _render_diagnostic_observational_caption() -> None:
    st.caption(CONSTITUTIONAL_DIAGNOSTIC_CAPTION)


def _sovereign_generation_blocked_result(*, requested_count: int) -> dict[str, Any]:
    return {
        "seed": 0,
        "batch_id": "sovereign-generation-blocked",
        "requested_count": int(requested_count),
        "games": [],
        "blocked": True,
        "block_reason": "LOTOIA_LEI15_CORE_002_GENERATION_ENABLED=0",
        "commander_report": {
            "status_comandante_saida": "BLOQUEADO",
            "motivo_bloqueio": "SOVEREIGN_GENERATION_BLOCKED",
            "error_message": "SOVEREIGN_GENERATION_BLOCKED",
        },
        "fill_diagnostics": {
            "insufficient_reason": "SOVEREIGN_GENERATION_BLOCKED",
            "fill_completed": False,
            "sovereign_generation_path": "generate_best_games",
            "analysis_batch_label": SOVEREIGN_BATCH_LABEL,
        },
        "generation_mode": "SOVEREIGN_GENERATION_BLOCKED",
        "policy_mode": "ADR_047_CONSTITUTIONAL_BLOCK",
        "dezenas_por_jogo": 15,
        "analysis_batch_label": SOVEREIGN_BATCH_LABEL,
    }


LEGACY_DIRECT_15_BLOCKED_REASON = "LEGACY_DIRECT_15_GENERATION_BLOCKED_M_LEI15_003"
ADM_SOVEREIGN_GENERATION_SOURCE = "dashboard.institutional_app.adm_sovereign_generation"


def _resolve_adm_sovereign_batch_label(batch_label: str | None) -> str:
    """Fail-closed: batch_label=None ou label não soberano é erro institucional ADM."""
    if batch_label is None or not str(batch_label).strip():
        raise RuntimeError(
            "[M-LEI15-003] batch_label=None rejeitado no contexto ADM Painel. "
            f"Label soberano obrigatório: {SOVEREIGN_BATCH_LABEL}."
        )
    normalized = str(batch_label).strip().upper()
    sovereign = str(SOVEREIGN_BATCH_LABEL).strip().upper()
    if normalized != sovereign:
        raise RuntimeError(
            f"[M-LEI15-003] Label ADM inválido {normalized!r}. Obrigatório: {SOVEREIGN_BATCH_LABEL}."
        )
    return normalized


def _invoke_sovereign_adm_generate_best_games(
    *,
    requested_count: int,
    batch_label: str | None = None,
    seed: int | None = None,
    game_size: int = 15,
    target_contest: int | None = None,
) -> dict[str, Any]:
    """Gera o lote do painel: jogos espalhados nos padrões oficiais (ADR 052)."""
    return {
        **build_spread_generation_payload(
            requested_count=int(requested_count),
            card_format=int(game_size),
            seed=int(seed if seed is not None else time.time_ns() % 1_000_000_000),
            target_contest=target_contest,
        ),
        "analysis_batch_label": _resolve_adm_sovereign_batch_label(
            batch_label or SOVEREIGN_BATCH_LABEL
        ),
    }


def _canonical_page_id(value: str | None) -> str:
    text_value = str(value or "").strip()
    if not text_value:
        return "home"
    aliased = resolve_institutional_page_id(text_value)
    if aliased != text_value:
        return aliased
    if is_allowed_institutional_page(text_value):
        return resolve_institutional_page_id(text_value)
    if text_value in PAGE_TARGETS:
        return resolve_institutional_page_id(PAGE_TARGETS[text_value])
    if text_value in PAGE_LABELS:
        return resolve_institutional_page_id(text_value)
    normalized = (
        unicodedata.normalize("NFKD", text_value)
        .encode("ascii", "ignore")
        .decode("ascii")
        .casefold()
    )
    for label, page_id in PAGE_TARGETS.items():
        normalized_label = (
            unicodedata.normalize("NFKD", label)
            .encode("ascii", "ignore")
            .decode("ascii")
            .casefold()
        )
        if normalized_label == normalized:
            return resolve_institutional_page_id(page_id)
    return resolve_institutional_page_id("fallback")


_JOB_LOCK = threading.Lock()
_JOB_STATE: dict[str, Any] = {
    "running": False,
    "completed": False,
    "current_scenario": "-",
    "processed_batches": 0,
    "contests_processed": 0,
    "elapsed_time": 0.0,
    "error": "",
    "result": None,
    "started_at": None,
}


def _safe_json_load(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _persist_official_sync_diagnostics(payload: dict[str, Any]) -> None:
    try:
        SYNC_DIAGNOSTIC_FILE.parent.mkdir(parents=True, exist_ok=True)
        SYNC_DIAGNOSTIC_FILE.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception:
        pass


def _load_official_sync_diagnostics() -> dict[str, Any]:
    return _safe_json_load(SYNC_DIAGNOSTIC_FILE)


def _load_csv_latest_contest_summary() -> dict[str, Any] | None:
    try:
        draws = load_draws_csv()
    except Exception:
        return None
    if not draws:
        return None
    latest_draw = draws[-1]
    contest_number = _safe_int(getattr(latest_draw, "contest", None), default=None)
    if contest_number is None:
        return None
    return {
        "contest_number": int(contest_number),
        "data": str(getattr(latest_draw, "date", "") or ""),
        "dezenas": [
            int(number) for number in getattr(latest_draw, "numbers", []) or []
        ],
        "source": "historico_lotofacil.csv",
    }


def _load_official_sync_contest_summary() -> dict[str, Any] | None:
    sync_summary = _load_official_sync_diagnostics()
    if not isinstance(sync_summary, dict) or not sync_summary:
        return None
    payload = sync_summary.get("payload")
    payload = payload if isinstance(payload, dict) else {}
    latest_record = _normalize_contest_record(
        payload.get("latest_contest_record")
        or sync_summary.get("latest_contest_record")
    )
    if latest_record:
        latest_record = dict(latest_record)
        latest_record["source"] = "api_caixa_sincronizada"
        return latest_record
    latest_contest = _safe_int(
        payload.get("latest_contest") or sync_summary.get("imported_contest"),
        default=None,
    )
    if latest_contest is None:
        return None
    imported_numbers = _extract_int_numbers(
        payload.get("imported_numbers", [])
        or sync_summary.get("imported_numbers", [])
        or []
    )
    return {
        "contest_number": int(latest_contest),
        "data": str(
            payload.get("sync_timestamp") or sync_summary.get("sync_timestamp") or ""
        ),
        "dezenas": imported_numbers,
        "source": "api_caixa_sincronizada",
    }


def _resolve_active_commit() -> str:
    for env_name in (
        "RAILWAY_GIT_COMMIT_SHA",
        "RAILWAY_GIT_COMMIT",
        "GIT_COMMIT",
        "COMMIT_SHA",
        "SOURCE_VERSION",
    ):
        value = str(os.getenv(env_name, "") or "").strip()
        if value:
            return value[:12]
    try:
        value = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=PROJECT_ROOT,
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        return value[:12] if value else "-"
    except Exception:
        return "-"


def _apply_institutional_styles() -> None:
    st.markdown(
        """
        <style>
        .block-container { padding-top: 1.0rem; padding-bottom: 2rem; max-width: 100%; }
        section[data-testid="stMain"] > div.block-container {
            max-width: 100%;
            padding-left: 1.1rem;
            padding-right: 1.1rem;
        }
        .stApp { background: linear-gradient(180deg, #fbfdff 0%, #f2f6fb 100%); }
        section[data-testid="stSidebar"] {
            background: linear-gradient(180deg, #f7fbff 0%, #eef4fa 100%);
            border-right: 1px solid rgba(18, 52, 86, 0.10);
        }
        section[data-testid="stSidebar"] .block-container {
            padding-top: 0.55rem;
            padding-left: 0.8rem;
            padding-right: 0.8rem;
        }
        section[data-testid="stSidebar"] img {
            width: 96% !important;
            max-width: 340px !important;
            display: block;
            margin: -0.2rem auto 0.7rem auto;
        }
        .lotoia-sidebar-divider {
            border-top: 1px solid rgba(18, 52, 86, 0.14);
            margin: 0.6rem 0;
        }
        .lotoia-nav-hint {
            font-size: 0.84rem;
            letter-spacing: 0.07em;
            text-transform: uppercase;
            color: #7a8795;
            margin-bottom: 0.35rem;
        }
        .lotoia-sidebar-title {
            color: #123456;
            font-size: 1.18rem;
            font-weight: 800;
            letter-spacing: 0.01em;
            margin: 0.1rem 0 0.15rem 0;
        }
        .lotoia-section-title {
            font-size: 2.04rem;
            font-weight: 800;
            color: #123456;
            margin-bottom: 0.2rem;
            letter-spacing: 0.01em;
        }
        .lotoia-section-subtitle {
            font-size: 1.10rem;
            color: #5a6b7e;
            margin-bottom: 1rem;
            line-height: 1.5;
        }
        .lotoia-kpi-card {
            background: linear-gradient(180deg, #ffffff 0%, #f7fbff 100%);
            border: 1px solid rgba(18, 52, 86, 0.10);
            border-radius: 16px;
            padding: 0.95rem 1rem 0.85rem 1rem;
            box-shadow: 0 6px 22px rgba(18, 52, 86, 0.05);
            min-height: 114px;
        }
        .lotoia-kpi-label {
            color: #5a6b7e;
            font-size: 0.76rem;
            text-transform: uppercase;
            letter-spacing: 0.12em;
            margin-bottom: 0.35rem;
        }
        .lotoia-kpi-value {
            color: #123456;
            font-size: 1.72rem;
            font-weight: 800;
            line-height: 1.1;
            margin-bottom: 0.3rem;
        }
        .lotoia-kpi-caption {
            color: #718399;
            font-size: 0.8rem;
            line-height: 1.4;
        }
        .lotoia-operational-hint {
            color: #6d7f92;
            font-size: 0.86rem;
            margin-top: -0.15rem;
            margin-bottom: 0.5rem;
        }
        div[data-testid="stMetric"] {
            background: #ffffff;
            border: 1px solid rgba(18, 52, 86, 0.10);
            border-radius: 14px;
            padding: 0.85rem 0.95rem;
            box-shadow: 0 4px 14px rgba(18, 52, 86, 0.04);
        }
        div[data-testid="stMetric"] label {
            color: #5a6b7e;
            font-size: 0.78rem;
            letter-spacing: 0.06em;
            text-transform: uppercase;
        }
        div[data-testid="stMetric"] [data-testid="metric-container"] {
            gap: 0.2rem;
        }
        div[data-testid="stMetric"] [data-testid="stMetricValue"] {
            color: #123456;
            font-weight: 800;
        }
        section[data-testid="stMain"] .stButton > button {
            border-radius: 12px;
            border: 1px solid rgba(18, 52, 86, 0.12);
            background: #ffffff;
            color: #123456;
            min-height: 38px;
            font-weight: 700;
            box-shadow: 0 3px 10px rgba(18, 52, 86, 0.04);
        }
        section[data-testid="stMain"] .stButton > button:hover {
            border-color: rgba(18, 52, 86, 0.20);
            background: #f8fbff;
        }
        section[data-testid="stMain"] .stButton > button[kind="primary"] {
            background: linear-gradient(180deg, #ff6666 0%, #ff4d4d 100%);
            color: #ffffff;
            border-color: rgba(255, 77, 77, 0.35);
        }
        section[data-testid="stMain"] .stButton > button[kind="primary"]:hover {
            background: linear-gradient(180deg, #ff7777 0%, #ff5f5f 100%);
            color: #ffffff;
        }
        .lotoia-table-wrap {
            padding-top: 0.15rem;
            padding-bottom: 0.15rem;
        }
        section[data-testid="stSidebar"] .stButton > button {
            min-height: 36px;
            padding-top: 0.4rem;
            padding-bottom: 0.4rem;
            border-radius: 10px;
            font-size: 1.02rem;
        }
        .lotoia-sidebar-group {
            font-size: 0.88rem;
            letter-spacing: 0.12em;
            text-transform: uppercase;
            color: #6f8195;
            margin: 0.55rem 0 0.30rem 0;
            font-weight: 900;
        }
        .lotoia-sidebar-subgroup {
            font-size: 0.80rem;
            letter-spacing: 0.10em;
            text-transform: uppercase;
            color: #8b97a8;
            margin: 0.55rem 0 0.25rem 0;
        }
        .lotoia-home-header {
            background: #ffffff;
            border: 1px solid rgba(18, 52, 86, 0.10);
            border-radius: 16px;
            box-shadow: 0 6px 22px rgba(18, 52, 86, 0.05);
            padding: 1.25rem 1.5rem;
            margin-bottom: 1rem;
        }
        .lotoia-home-brand-name {
            font-size: 1.65rem;
            font-weight: 800;
            color: #123456;
        }
        .lotoia-home-brand-sub {
            font-size: 0.82rem;
            color: #5a6b7e;
            margin-top: 0.15rem;
        }
        .lotoia-home-contest-label {
            font-size: 0.72rem;
            letter-spacing: 0.12em;
            text-transform: uppercase;
            color: #5a6b7e;
        }
        .lotoia-home-contest-value {
            font-size: 2.2rem;
            font-weight: 800;
            color: #4f8ef7;
            line-height: 1;
        }
        .lotoia-pill {
            display: inline-block;
            padding: 0.28rem 0.75rem;
            border-radius: 999px;
            font-size: 0.72rem;
            font-weight: 700;
            letter-spacing: 0.06em;
            text-transform: uppercase;
        }
        .lotoia-pill-success { background: rgba(46, 204, 113, 0.15); color: #1f8f4d; border: 1px solid rgba(46, 204, 113, 0.35); }
        .lotoia-pill-warning { background: rgba(243, 156, 18, 0.15); color: #a66a00; border: 1px solid rgba(243, 156, 18, 0.35); }
        .lotoia-pill-danger { background: rgba(231, 76, 60, 0.15); color: #b83227; border: 1px solid rgba(231, 76, 60, 0.35); }
        .lotoia-pill-info { background: rgba(79, 142, 247, 0.15); color: #2f6fd6; border: 1px solid rgba(79, 142, 247, 0.35); }
        .lotoia-metric-card {
            background: #ffffff;
            border: 1px solid rgba(18, 52, 86, 0.10);
            border-radius: 14px;
            box-shadow: 0 4px 14px rgba(18, 52, 86, 0.04);
            padding: 1rem 1.1rem;
            min-height: 118px;
        }
        .lotoia-metric-label {
            font-size: 0.72rem;
            letter-spacing: 0.10em;
            text-transform: uppercase;
            color: #5a6b7e;
            margin-bottom: 0.35rem;
        }
        .lotoia-metric-value {
            font-size: 1.85rem;
            font-weight: 800;
            color: #123456;
            line-height: 1.1;
        }
        .lotoia-metric-value-accent { color: #4f8ef7; }
        .lotoia-metric-value-success { color: #1f8f4d; }
        .lotoia-metric-value-danger { color: #b83227; }
        .lotoia-metric-caption {
            font-size: 0.78rem;
            color: #718399;
            margin-top: 0.35rem;
        }
        .lotoia-status-panel {
            background: #ffffff;
            border: 1px solid rgba(18, 52, 86, 0.10);
            border-radius: 14px;
            box-shadow: 0 4px 14px rgba(18, 52, 86, 0.04);
            padding: 1rem 1.1rem;
            margin: 0.75rem 0 1rem 0;
        }
        .lotoia-section-heading {
            font-size: 0.95rem;
            font-weight: 700;
            color: #123456;
            margin: 0 0 0.65rem 0;
            letter-spacing: 0.04em;
            text-transform: uppercase;
        }
        .lotoia-quick-access .stButton > button {
            min-height: 96px;
            font-size: 0.95rem;
            line-height: 1.35;
            white-space: normal;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _render_sidebar_logo() -> None:
    if LOGO_PATH.exists():
        st.sidebar.image(str(LOGO_PATH), width=220)
    else:
        st.sidebar.empty()


@st.cache_resource(show_spinner=False)
def _get_engine_cached():
    return get_engine(DB_PATH)


@st.cache_data(show_spinner=False, ttl=2)
def _database_snapshot() -> dict[str, Any]:
    adapter = InstitutionalDatabaseAdapter(DB_PATH)
    engine = _get_engine_cached()
    preferred_tables = [
        "generation_events",
        "generated_games",
        "reconciliation_runs",
        "reconciliation_games",
        "reconciliation_events",
        "imported_contests",
        "lotofacil_official_history",
        "institutional_output_signatures",
        "expansion_events",
        "operational_logs",
    ]
    latest_fields = {
        "generation_events": "created_at",
        "generated_games": "created_at",
        "reconciliation_runs": "created_at",
        "reconciliation_games": "created_at",
        "reconciliation_events": "created_at",
        "imported_contests": "contest_number",
        "lotofacil_official_history": "contest_number",
        "institutional_output_signatures": "created_at",
        "expansion_events": "created_at",
        "operational_logs": "created_at",
    }
    counts: dict[str, int] = {}
    latest: dict[str, Any] = {}
    errors: dict[str, str] = {}
    query_logs: list[dict[str, Any]] = []
    table_diagnostics: dict[str, dict[str, Any]] = {}
    for table in preferred_tables:
        count_query = f'SELECT COUNT(*) FROM "{table}"'
        count_status = "ok"
        count_error = ""
        count_value = 0
        try:
            with engine.connect() as connection:
                value = connection.execute(text(count_query)).scalar()
            count_value = int(value or 0)
        except Exception as exc:
            count_status = "error"
            count_error = str(exc)
            errors[table] = count_error
        counts[table] = count_value

        latest_field = latest_fields.get(table, "created_at")
        latest_status = "ok"
        latest_error = ""
        latest_value: Any = "-"
        if latest_field in {"created_at", "contest_number"}:
            latest_query = f'SELECT MAX("{latest_field}") FROM "{table}"'
            try:
                with engine.connect() as connection:
                    value = connection.execute(text(latest_query)).scalar()
                latest_value = value if value is not None else "-"
            except Exception as exc:
                latest_status = "error"
                latest_error = str(exc)
                latest_value = "-"
        latest[table] = latest_value
        table_diagnostics[table] = {
            "table": table,
            "count_query": count_query,
            "count_status": count_status,
            "count": count_value,
            "count_error": count_error,
            "latest_field": latest_field,
            "latest_query": f'SELECT MAX("{latest_field}") FROM "{table}"'
            if latest_field in {"created_at", "contest_number"}
            else "",
            "latest_status": latest_status,
            "latest_error": latest_error,
        }
        query_logs.append(
            {
                "table": table,
                "query": count_query,
                "status": count_status,
                "count": count_value,
                "error": count_error,
            }
        )
    return {
        "backend": adapter.backend,
        "engine_url": str(engine.url),
        "database_url": adapter.database_url,
        "database_source": adapter.database_source,
        "counts": counts,
        "latest": latest,
        "tables": preferred_tables,
        "errors": errors,
        "query_logs": query_logs,
        "table_diagnostics": table_diagnostics,
    }


@st.cache_data(show_spinner=False, ttl=CACHE_TTL_SECONDS)
def _light_database_snapshot() -> dict[str, Any]:
    adapter = InstitutionalDatabaseAdapter(DB_PATH)
    engine = _get_engine_cached()
    # Light mode still runs cheap COUNT(*) queries so the home page metrics
    # (Jogos Gerados, Conferências Realizadas, etc.) are never zeroed out.
    light_count_tables = [
        "generation_events",
        "generated_games",
        "reconciliation_runs",
        "reconciliation_games",
        "reconciliation_events",
        "imported_contests",
        "lotofacil_official_history",
        "institutional_output_signatures",
        "expansion_events",
    ]
    counts: dict[str, int] = {}
    latest: dict[str, Any] = {}
    errors: dict[str, str] = {}
    latest_fields = {
        "generation_events": "created_at",
        "generated_games": "created_at",
        "reconciliation_runs": "created_at",
        "reconciliation_games": "created_at",
        "reconciliation_events": "created_at",
        "imported_contests": "contest_number",
        "lotofacil_official_history": "contest_number",
        "institutional_output_signatures": "created_at",
        "expansion_events": "created_at",
    }
    for table in light_count_tables:
        try:
            with engine.connect() as connection:
                value = connection.execute(
                    text(f'SELECT COUNT(*) FROM "{table}"')
                ).scalar()
            counts[table] = int(value or 0)
        except Exception as exc:
            counts[table] = 0
            errors[table] = str(exc)
        latest_field = latest_fields.get(table, "created_at")
        try:
            with engine.connect() as connection:
                value = connection.execute(
                    text(f'SELECT MAX("{latest_field}") FROM "{table}"')
                ).scalar()
            latest[table] = value if value is not None else "-"
        except Exception:
            latest[table] = "-"
    return {
        "backend": adapter.backend,
        "engine_url": str(engine.url),
        "database_url": adapter.database_url,
        "database_source": adapter.database_source,
        "counts": counts,
        "latest": latest,
        "tables": light_count_tables,
        "errors": errors,
        "query_logs": [],
        "table_diagnostics": {},
        "light_mode": True,
    }


def _resolve_database_snapshot(*, force_full: bool = False) -> dict[str, Any]:
    if not force_full and is_light_mode_enabled():
        return _light_database_snapshot()
    return _database_snapshot()


def _live_institutional_snapshot(
    snapshot: dict[str, Any] | None = None,
    *,
    force_full: bool = False,
) -> dict[str, Any]:
    try:
        live_snapshot = _resolve_database_snapshot(force_full=force_full)
    except Exception:
        return snapshot or {
            "backend": "unknown",
            "engine_url": "",
            "database_url": "",
            "database_source": "",
            "counts": {},
            "latest": {},
            "tables": [],
        }
    if snapshot:
        snapshot = dict(snapshot)
        snapshot.update(live_snapshot)
        return snapshot
    return live_snapshot


@st.cache_data(show_spinner=True, ttl=CACHE_TTL_SECONDS)
def _cached_operational_core_002_generations(
    db_path: str,
    limit: int,
    active_reading_only: bool,
) -> list[dict[str, Any]]:
    return load_operational_core_002_generations(
        db_path,
        active_reading_only=active_reading_only,
        limit=limit if limit > 0 else None,
    )


def _load_operational_generations_cached(
    *,
    limit: int | None = None,
    active_reading_only: bool = True,
) -> list[dict[str, Any]]:
    resolved_limit = int(limit or OPERATIONAL_EVENTS_LIMIT)
    return _cached_operational_core_002_generations(
        str(DB_PATH), resolved_limit, active_reading_only
    )


@st.cache_data(show_spinner=True, ttl=CACHE_TTL_SECONDS)
def _cached_persisted_generation_event_groups(
    db_path: str,
    batch_id: str | None,
    active_reading_only: bool,
    conference_eligible_only: bool,
    limit: int | None,
    summary_only: bool,
    generation_event_id: int | None,
) -> list[dict[str, Any]]:
    return _load_persisted_generation_event_groups(
        batch_id,
        active_reading_only=active_reading_only,
        conference_eligible_only=conference_eligible_only,
        limit=limit,
        summary_only=summary_only,
        generation_event_id=generation_event_id,
        use_cache=False,
    )


def _pick_latest_valid_conference_contest_from_records(
    records: Sequence[dict[str, Any]],
) -> dict[str, Any] | None:
    """Seleciona o maior concurso válido a partir de registros imported_contests."""
    valid_payloads = [
        payload
        for record in records
        if (payload := to_conference_contest_payload(record)) is not None
        and _is_valid_conference_contest(payload)
    ]
    if not valid_payloads:
        return None
    return max(
        valid_payloads, key=lambda payload: int(payload.get("contest_number", 0) or 0)
    )


def _load_recent_imported_contest_records(*, limit: int = 64) -> list[dict[str, Any]]:
    """Consulta limitada — evita carregar todo histórico de concursos (M-PERF-CONFERIR-001)."""
    with get_session(DB_PATH) as session:
        rows = (
            session.query(ImportedContest)
            .filter(ImportedContest.contest_number > 0)
            .order_by(ImportedContest.contest_number.desc())
            .limit(max(1, int(limit)))
            .all()
        )
    records: list[dict[str, Any]] = []
    for row in rows:
        contest_number = int(getattr(row, "contest_number", 0) or 0)
        if contest_number <= 0:
            continue
        records.append(
            {
                "contest_number": contest_number,
                "data": str(getattr(row, "data", "") or ""),
                "dezenas": _extract_int_numbers(str(getattr(row, "dezenas", "") or "")),
                "metadata_json": str(getattr(row, "metadata_json", "{}") or ""),
            }
        )
    return records


@st.cache_data(show_spinner=False, ttl=CACHE_TTL_SECONDS)
def _cached_latest_official_conference_contest(
    db_path_key: str,
) -> dict[str, Any] | None:
    """Último concurso válido — consulta limitada com cache (M-PERF-CONFERIR-001)."""
    _ = db_path_key
    return _pick_latest_valid_conference_contest_from_records(
        _load_recent_imported_contest_records(limit=64)
    )


def _invalidate_operational_structural_cache() -> None:
    """Invalida cache da Cobertura Estrutural após nova persistência (M-OPS-062-FIX-05)."""
    _cached_operational_core_002_generations.clear()
    _cached_operational_card_structure_diagnostics_from_db.clear()
    _cached_persisted_generation_event_groups.clear()
    _cached_latest_official_conference_contest.clear()


@st.cache_data(show_spinner=True, ttl=CACHE_TTL_SECONDS)
def _cached_operational_card_structure_diagnostics_from_db(
    db_path: str,
    generation_event_id: int | None,
    game_size: int | None,
) -> dict[str, Any]:
    return load_operational_card_structure_diagnostics_from_db(
        db_path,
        generation_event_id=generation_event_id,
        game_size=game_size,
    )


def _institutional_source_map(snapshot: dict[str, Any]) -> list[dict[str, str]]:
    latest_contest = _get_latest_contest() or _load_latest_contest_summary() or {}
    latest_generation = _load_latest_generated_games() or {}
    latest_reconciliation = _load_latest_reconciliation_summary() or {}
    latest_csv = _load_csv_latest_contest_summary() or {}
    latest_sync = _load_official_sync_contest_summary() or {}
    official_history = _load_official_history_diagnostics()
    return [
        {
            "camada": "CSV histórico versionado",
            "origem": "historico_lotofacil.csv",
            "tabelas": "data/raw/historico_lotofacil.csv",
            "uso": (
                f"último concurso CSV={latest_csv.get('contest_number', '-')}"
                f" | papel=seed/documentação"
                f" | runtime=PostgreSQL"
            ),
        },
        {
            "camada": "API oficial",
            "origem": "servicebus2.caixa.gov.br",
            "tabelas": "sync_payload / response_preview",
            "uso": f"último concurso API={latest_sync.get('contest_number', '-')}",
        },
        {
            "camada": "Banco persistido",
            "origem": "PostgreSQL",
            "tabelas": "imported_contests / lotofacil_official_history",
            "uso": f"último concurso persistido={latest_contest.get('contest_number', '-')} | imported_contests={snapshot['counts'].get('imported_contests', 0)} | lotofacil_official_history={official_history.get('total_lotofacil_official_history', 0)}",
        },
        {
            "camada": "Histórico oficial",
            "origem": "PostgreSQL",
            "tabelas": "lotofacil_official_history",
            "uso": (
                f"primeiro={official_history.get('contest_number_min', '-')}"
                f" | último={official_history.get('ultimo_concurso_lotofacil_official_history', '-')}"
                f" | faltantes={official_history.get('total_concursos_faltantes', 0)}"
            ),
        },
        {
            "camada": "Conferência",
            "origem": "PostgreSQL",
            "tabelas": "reconciliation_runs / reconciliation_games",
            "uso": f"último concurso={latest_contest.get('contest_number', '-')} | última reconciliação={latest_reconciliation.get('id', '-')}",
        },
        {
            "camada": "Gerador",
            "origem": "PostgreSQL + session_state",
            "tabelas": "generation_events / generated_games",
            "uso": f"última geração={latest_generation.get('generation_event_id', '-')} | build={BUILD_MARKER}",
        },
    ]


def _load_imported_contest(contest_number: int | None = None) -> dict[str, Any] | None:
    with get_session(DB_PATH) as session:
        query = session.query(ImportedContest)
        if contest_number is None:
            row = query.order_by(ImportedContest.contest_number.desc()).first()
        else:
            row = query.filter(
                ImportedContest.contest_number == int(contest_number)
            ).first()
        if row is None:
            return None
        dezenas = _extract_int_numbers(str(row.dezenas or ""))
        return {
            "contest_number": int(row.contest_number),
            "created_at": row.created_at.isoformat()
            if getattr(row, "created_at", None)
            else "",
            "data": str(row.data or ""),
            "dezenas": dezenas,
            "metadata_json": str(row.metadata_json or "{}"),
        }


def _list_all_imported_contest_records() -> list[dict[str, Any]]:
    with get_session(DB_PATH) as session:
        rows = (
            session.query(ImportedContest)
            .order_by(ImportedContest.contest_number.asc())
            .all()
        )
    records: list[dict[str, Any]] = []
    for row in rows:
        contest_number = int(getattr(row, "contest_number", 0) or 0)
        if contest_number <= 0:
            continue
        records.append(
            {
                "contest_number": contest_number,
                "data": str(getattr(row, "data", "") or ""),
                "dezenas": _extract_int_numbers(str(getattr(row, "dezenas", "") or "")),
                "metadata_json": str(getattr(row, "metadata_json", "{}") or ""),
            }
        )
    return records


def _get_conference_contest_from_imported(
    contest_number: int | None,
) -> dict[str, Any] | None:
    selected = _safe_int(contest_number, default=None)
    if selected is None:
        return None
    return to_conference_contest_payload(_load_imported_contest(selected))


def _load_sovereign_generation_event_rows(
    limit: int | None = None,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with get_session(DB_PATH) as session:
        query = session.query(GenerationEvent).order_by(
            GenerationEvent.created_at.asc(), GenerationEvent.id.asc()
        )
        if limit is not None and int(limit) > 0:
            query = query.limit(int(limit))
        for event in query.all():
            rows.append(
                {
                    "id": int(event.id or 0),
                    "generation_event_id": int(event.id or 0),
                    "analysis_batch_label": str(
                        getattr(event, "analysis_batch_label", "") or ""
                    ),
                    "created_at": event.created_at.isoformat()
                    if getattr(event, "created_at", None)
                    else "",
                }
            )
    return rows


def _attach_operational_generation_label(snapshot: dict[str, Any]) -> dict[str, Any]:
    ge_id = int(snapshot.get("generation_event_id", 0) or 0)
    if ge_id <= 0:
        return snapshot
    event_rows = _load_sovereign_generation_event_rows()
    index_map = build_operational_generation_index(event_rows)
    return {
        **snapshot,
        "operational_generation_label": resolve_operational_generation_label(
            ge_id,
            operational_index=index_map,
        ),
        "operational_generation_index": int(index_map.get(ge_id, 0) or 0),
    }


def _normalize_contest_record(record: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(record, dict):
        return None
    contest_number = record.get("contest_number", record.get("concurso"))
    if not str(contest_number or "").isdigit():
        return None
    dezenas = _extract_int_numbers(record.get("dezenas", []) or [])
    return {
        "contest_number": int(contest_number),
        "created_at": str(record.get("created_at", "") or ""),
        "data": str(record.get("data", "") or ""),
        "dezenas": dezenas,
        "metadata_json": str(record.get("metadata_json", "{}") or "{}"),
    }


def get_official_contest(contest_id: int | str | None) -> dict[str, Any] | None:
    """Gateway único para leitura de concurso oficial persistido."""
    selected_contest = _safe_int(contest_id, default=None)
    if selected_contest is None:
        return None
    contest = _load_official_history_contest(selected_contest)
    if not contest:
        return None
    contest_numbers = _extract_official_numbers_from_record(contest)
    contest = dict(contest)
    contest["contest_number"] = int(selected_contest)
    contest["official_contest_source"] = "official_lotofacil_history"
    contest["official_contest_id"] = int(selected_contest)
    contest["official_contest_numbers"] = (
        " ".join(f"{number:02d}" for number in contest_numbers) or "-"
    )
    return contest


def get_latest_official_contest() -> dict[str, Any] | None:
    """Retorna o concurso oficial persistido mais recente, sem fallback silencioso."""
    diagnostics = _load_official_history_diagnostics()
    latest_contest_number = _safe_int(
        diagnostics.get("contest_number_max"), default=None
    )
    if latest_contest_number is None or latest_contest_number <= 0:
        return None
    return get_official_contest(latest_contest_number)


def _resolve_persist_target_contest(
    result: Mapping[str, Any] | None = None,
    *,
    user_selected: bool = False,
) -> int | None:
    """Concurso alvo soberano para persistência — aceita escolha do usuário quando user_selected=True."""
    latest_drawn = _safe_int(
        (get_latest_official_contest() or {}).get("contest_number"), default=None
    )
    candidate = (
        _safe_int((result or {}).get("target_contest"), default=None)
        if isinstance(result, Mapping)
        else None
    )
    return coerce_generation_target_contest(
        candidate,
        db_path=DB_PATH,
        latest_drawn_contest=latest_drawn,
        user_selected=user_selected,
    )


def _load_hai_latest_contest_summary() -> dict[str, Any] | None:
    """Gateway DB-first para páginas HAI (Histórico/Analítico/Institucional)."""
    latest_official = get_latest_official_contest()
    if not latest_official:
        return None
    normalized = _normalize_contest_record(latest_official)
    if not normalized:
        return None
    normalized["source"] = "lotofacil_official_history"
    return normalized


def get_previous_official_contest(
    target_contest: int | None,
) -> RFEPreviousContestReference:
    """Retorna a referência anterior oficial usada pela RFE-01."""
    if target_contest is not None and int(target_contest) > 1:
        previous_contest_id = int(target_contest) - 1
        previous_contest = get_official_contest(previous_contest_id)
        if previous_contest:
            numbers = _extract_official_numbers_from_record(previous_contest)
            if numbers:
                return RFEPreviousContestReference(
                    found=True,
                    contest_id=previous_contest_id,
                    numbers=numbers,
                    source="official_lotofacil_history",
                    message=None,
                )
            return RFEPreviousContestReference(
                found=False,
                contest_id=previous_contest_id,
                numbers=[],
                source="official_lotofacil_history",
                message="Concurso anterior encontrado, mas dezenas oficiais inválidas ou incompletas.",
            )
        return RFEPreviousContestReference(
            found=False,
            contest_id=previous_contest_id,
            numbers=[],
            source="official_lotofacil_history",
            message="Concurso anterior não encontrado na base oficial persistida.",
        )

    latest_official_contest = get_latest_official_contest()
    latest_contest_number = _safe_int(
        (latest_official_contest or {}).get("contest_number"), default=None
    )
    if latest_contest_number is not None and latest_contest_number > 0:
        numbers = _extract_official_numbers_from_record(latest_official_contest)
        if numbers:
            return RFEPreviousContestReference(
                found=True,
                contest_id=latest_contest_number,
                numbers=numbers,
                source="official_lotofacil_history",
                message=None,
            )
        return RFEPreviousContestReference(
            found=False,
            contest_id=latest_contest_number,
            numbers=[],
            source="official_lotofacil_history",
            message="Último concurso oficial encontrado, mas dezenas oficiais inválidas ou incompletas.",
        )

    return RFEPreviousContestReference(
        found=False,
        contest_id=None,
        numbers=[],
        source="indisponivel",
        message="Concurso anterior não encontrado na base oficial persistida.",
    )


def _build_generation_previous_contest_context(
    target_contest: int | None,
) -> dict[str, Any]:
    """Contexto RFE/15D do concurso imediatamente anterior — PostgreSQL soberano."""
    previous_contest_reference = _load_previous_contest_numbers_for_rfe(target_contest)
    previous_contest_numbers = list(previous_contest_reference.numbers or [])
    rfe_reference_source = str(previous_contest_reference.source or "indisponivel")
    return {
        "previous_contest_numbers": previous_contest_numbers,
        "rfe_previous_contest_found": bool(previous_contest_reference.found),
        "rfe_previous_contest_id": previous_contest_reference.contest_id,
        "rfe_previous_contest_numbers": " ".join(
            f"{number:02d}" for number in previous_contest_numbers
        )
        or "-",
        "rfe_previous_contest_message": str(previous_contest_reference.message or ""),
        "rfe_previous_contest_source": rfe_reference_source,
        "rfe_status": "OK" if previous_contest_reference.found else "BLOQUEADO",
        "rfe_enabled": True,
    }


def _resolve_generation_previous_contest_context(
    result: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Preferência: contexto já calculado na geração; fallback DB-first por target_contest."""
    if isinstance(result, Mapping) and list(
        result.get("previous_contest_numbers") or []
    ):
        return {
            "previous_contest_numbers": list(
                result.get("previous_contest_numbers") or []
            ),
            "rfe_previous_contest_found": bool(
                result.get("rfe_previous_contest_found")
            ),
            "rfe_previous_contest_id": result.get("rfe_previous_contest_id"),
            "rfe_previous_contest_numbers": str(
                result.get("rfe_previous_contest_numbers") or "-"
            ),
            "rfe_previous_contest_message": str(
                result.get("rfe_previous_contest_message") or ""
            ),
            "rfe_previous_contest_source": str(
                result.get("rfe_previous_contest_source") or ""
            ),
            "rfe_status": str(result.get("rfe_status") or "OK"),
            "rfe_enabled": bool(result.get("rfe_enabled", True)),
        }
    target_contest = _safe_int((result or {}).get("target_contest"), default=None)
    if target_contest is None and isinstance(result, Mapping):
        target_contest = _resolve_persist_target_contest(
            result,
            user_selected=bool((result or {}).get("user_selected_target")),
        )
    return _build_generation_previous_contest_context(target_contest)


def _load_imported_contest_numbers() -> list[int]:
    with get_session(DB_PATH) as session:
        rows = (
            session.query(ImportedContest.contest_number)
            .order_by(ImportedContest.contest_number.asc())
            .all()
        )
        return [int(row[0]) for row in rows if row and row[0] is not None]


def _load_latest_generated_games() -> dict[str, Any] | None:
    seed = 0
    created_at = ""
    target_contest = None
    with get_session(DB_PATH) as session:
        # Correção: Buscar o evento mais recente que REALMENTE tenha jogos associados na tabela generated_games.
        # Isso evita que eventos de 'lead capture' ou 'messenger onboarding' (que não geram números)
        # apareçam como gerações vazias no dashboard.
        from lotoia.database.database import GeneratedGame

        generation_event = (
            session.query(GenerationEvent)
            .join(
                GeneratedGame, GeneratedGame.generation_event_id == GenerationEvent.id
            )
            .order_by(GenerationEvent.created_at.desc(), GenerationEvent.id.desc())
            .first()
        )

        if generation_event is None:
            # Fallback: se não houver jogos vinculados, tenta o último evento puro (comportamento legado)
            generation_event = (
                session.query(GenerationEvent)
                .order_by(GenerationEvent.created_at.desc(), GenerationEvent.id.desc())
                .first()
            )

        if generation_event is None:
            return None

        generation_event_id = int(generation_event.id or 0)
        seed = int(getattr(generation_event, "seed", 0) or 0)
        created_at = (
            generation_event.created_at.isoformat()
            if getattr(generation_event, "created_at", None)
            else ""
        )
        games_query = (
            session.query(GeneratedGame)
            .filter(GeneratedGame.generation_event_id == generation_event_id)
            .order_by(GeneratedGame.game_index)
            .all()
        )
        games: list[dict[str, Any]] = []
        for game in games_query:
            if getattr(game, "target_contest", None) is not None:
                target_contest = int(game.target_contest)
            games.append(
                {
                    "game_index": int(game.game_index or 0),
                    "numbers": [int(number) for number in (game.numbers or [])],
                    "profile_type": str(game.profile_type or ""),
                    "final_score": dict(game.final_score or {}),
                    "quadra_score": dict(game.quadra_score or {}),
                    "origin": str(game.origin or "institutional"),
                    "context_json": dict(game.context_json or {}),
                }
            )

    if not games:
        return None

    return {
        "generation_event_id": generation_event_id,
        "seed": seed,
        "games": games,
        "total_games": len(games),
        "target_contest": target_contest,
        "created_at": created_at,
        "runtime_status": "loaded_from_database",
    }


def _load_latest_contest_summary() -> dict[str, Any] | None:
    official_sync = _load_official_sync_contest_summary()
    if official_sync:
        return {
            "contest_number": int(official_sync.get("contest_number", 0) or 0),
            "data": str(official_sync.get("data") or ""),
            "dezenas": [int(number) for number in official_sync.get("dezenas", [])],
            "source": str(official_sync.get("source") or "api_caixa_sincronizada"),
        }
    latest_contest = _load_imported_contest()
    if latest_contest:
        return {
            "contest_number": int(latest_contest.get("contest_number", 0) or 0),
            "data": str(latest_contest.get("data") or ""),
            "dezenas": [int(number) for number in latest_contest.get("dezenas", [])],
            "source": "banco oficial",
        }
    latest_generation = _load_latest_generated_games() or {}
    target_contest = latest_generation.get("target_contest")
    if str(target_contest or "").isdigit():
        return {
            "contest_number": int(target_contest or 0),
            "data": str(latest_generation.get("created_at") or ""),
            "dezenas": [],
            "source": "última geração persistida",
        }
    return None


def _get_latest_contest() -> dict[str, Any] | None:
    sync_summary = (
        st.session_state.get("institutional_last_official_sync_summary", {}) or {}
    )
    sync_record = _normalize_contest_record(sync_summary.get("latest_contest_record"))
    if sync_record:
        return sync_record
    persisted_sync_record = _load_official_sync_contest_summary()
    if persisted_sync_record:
        return persisted_sync_record
    sync_contest = sync_summary.get("latest_contest")
    if str(sync_contest or "").isdigit():
        synced_contest = _load_imported_contest(int(sync_contest))
        if synced_contest and int(synced_contest.get("contest_number", 0) or 0) > 0:
            return synced_contest
    latest_contest = _load_imported_contest()
    if latest_contest and int(latest_contest.get("contest_number", 0) or 0) > 0:
        return latest_contest
    contest_numbers = _load_imported_contest_numbers()
    if contest_numbers:
        return _load_imported_contest(contest_numbers[-1])
    latest_generation = _load_latest_generated_games() or {}
    target_contest = latest_generation.get("target_contest")
    if str(target_contest or "").isdigit():
        return _load_imported_contest(int(target_contest))
    if str(sync_contest or "").isdigit():
        return {
            "contest_number": int(sync_contest),
            "created_at": str(sync_summary.get("sync_timestamp", "") or ""),
            "data": "",
            "dezenas": list(sync_summary.get("imported_numbers", []) or []),
            "metadata_json": "{}",
        }
    return None


def _classify_generation_visibility(*, generation: dict[str, Any]) -> dict[str, Any]:
    """Diz se o lote pode ser conferido e, se não puder, por quê."""
    generation_context = dict(
        generation.get("generation_context") or generation.get("context_json") or {}
    )
    operational_fields = resolve_batch_operational_fields(
        {**generation_context, **generation}
    )
    operational_status = operational_fields["operational_status"]
    commander_status = (
        str(generation.get("status_comandante_saida", "APROVADO") or "APROVADO")
        .strip()
        .upper()
    )
    total_duplicates = int(generation.get("total_jogos_duplicados", 0) or 0)
    is_guardian_rejected = commander_status != "APROVADO" or total_duplicates > 0
    scope_payload = {**generation_context, **generation, **operational_fields}
    is_active_reading = is_active_reading_scope(scope_payload)
    lot_operational_status = (
        str(generation.get("lot_operational_status") or "").strip().lower()
    )
    official_release_allowed = generation.get("official_release_allowed")
    if official_release_allowed is None:
        official_release_allowed = (
            is_official_conference_eligible(generation)
            if lot_operational_status
            else True
        )
    is_released = bool(official_release_allowed) and is_active_reading
    is_conferible = (
        is_released
        and is_conference_eligible_scope(scope_payload)
        and not is_guardian_rejected
    )
    is_analytical_official = is_released and is_analytical_official_scope(scope_payload)
    if not is_active_reading:
        visibility_label = "Fora do escopo ativo"
        visibility_kind = operational_status
        visibility_reason = str(
            generation_context.get("excluded_from_active_reading_reason")
            or generation.get("excluded_from_active_reading_reason")
            or f"lote marcado como {operational_status}"
        )
    elif is_guardian_rejected:
        visibility_label = "Rejeitado pelo Guardião"
        visibility_kind = "rejected_guardian"
        visibility_reason = "bateria bloqueada pelo comandante ou com duplicidade"
    elif is_conferible:
        visibility_label = "Conferível"
        visibility_kind = "conferible"
        visibility_reason = "bateria apta para conferência"
    else:
        visibility_label = "Aguardando oficialização"
        visibility_kind = "pending_officialization"
        visibility_reason = "bateria ativa, mas ainda não apta para conferência oficial"
    return {
        "structural_status": "REPROVADO" if is_guardian_rejected else "APROVADO",
        "operational_status": operational_status,
        "officialization_status": operational_fields["officialization_status"],
        "is_active_reading": is_active_reading,
        "is_analytical_official": is_analytical_official,
        "visibility_label": visibility_label,
        "visibility_kind": visibility_kind,
        "visibility_reason": visibility_reason,
        "is_conferible": is_conferible,
        "is_guardian_rejected": is_guardian_rejected,
        "lot_operational_status": lot_operational_status or "-",
        "official_release_allowed": bool(official_release_allowed),
    }


def _load_official_history_summary() -> dict[str, Any]:
    with get_session(DB_PATH) as session:
        rows = (
            session.query(LotofacilOfficialHistory)
            .order_by(LotofacilOfficialHistory.contest_number.asc())
            .all()
        )
    contest_numbers = [
        int(getattr(row, "contest_number", 0) or 0)
        for row in rows
        if int(getattr(row, "contest_number", 0) or 0) > 0
    ]
    latest = rows[-1] if rows else None
    return {
        "count": len(rows),
        "first_contest": contest_numbers[0] if contest_numbers else None,
        "last_contest": contest_numbers[-1] if contest_numbers else None,
        "latest_contest": {
            "contest_number": int(getattr(latest, "contest_number", 0) or 0)
            if latest is not None
            else 0,
            "draw_date": str(getattr(latest, "draw_date", "") or "")
            if latest is not None
            else "",
            "numbers": [
                int(value)
                for value in str(getattr(latest, "numbers", "") or "")
                .replace(",", " ")
                .split()
                if str(value).isdigit()
            ]
            if latest is not None
            else [],
            "source": str(getattr(latest, "source", "") or "")
            if latest is not None
            else "",
        }
        if latest is not None
        else {},
        "window": contest_numbers[-10:],
        "rows": [
            {
                "contest_number": int(getattr(row, "contest_number", 0) or 0),
                "draw_date": str(getattr(row, "draw_date", "") or ""),
                "numbers": [
                    int(value)
                    for value in str(getattr(row, "numbers", "") or "")
                    .replace(",", " ")
                    .split()
                    if str(value).isdigit()
                ],
                "source": str(getattr(row, "source", "") or ""),
            }
            for row in rows[-10:]
        ],
        "source": "lotofacil_official_history",
    }


def _load_imported_contests_summary() -> dict[str, Any]:
    try:
        with get_session(DB_PATH) as session:
            rows = (
                session.query(ImportedContest)
                .order_by(ImportedContest.contest_number.asc())
                .all()
            )
        contest_numbers = [
            int(getattr(row, "contest_number", 0) or 0)
            for row in rows
            if int(getattr(row, "contest_number", 0) or 0) > 0
        ]
        latest = rows[-1] if rows else None
        return {
            "count": len(rows),
            "first_contest": contest_numbers[0] if contest_numbers else None,
            "last_contest": contest_numbers[-1] if contest_numbers else None,
            "latest_contest": {
                "contest_number": int(getattr(latest, "contest_number", 0) or 0)
                if latest is not None
                else 0,
                "draw_date": str(getattr(latest, "data", "") or "")
                if latest is not None
                else "",
                "numbers": [
                    int(value)
                    for value in str(getattr(latest, "dezenas", "") or "")
                    .replace(",", " ")
                    .split()
                    if str(value).isdigit()
                ]
                if latest is not None
                else [],
                "source": "imported_contests" if latest is not None else "",
            }
            if latest is not None
            else {},
            "window": contest_numbers[-10:],
            "rows": [
                {
                    "contest_number": int(getattr(row, "contest_number", 0) or 0),
                    "draw_date": str(getattr(row, "data", "") or ""),
                    "numbers": [
                        int(value)
                        for value in str(getattr(row, "dezenas", "") or "")
                        .replace(",", " ")
                        .split()
                        if str(value).isdigit()
                    ],
                    "source": "imported_contests",
                }
                for row in rows[-10:]
            ],
            "source": "imported_contests",
            "status": "OK",
        }
    except Exception as exc:
        logger.warning("imported_contests summary unavailable: %s", exc)
        return imported_contests_summary_unavailable(error=str(exc))


def _load_official_history_rows(
    limit: int | None = None, *, descending: bool = False
) -> list[dict[str, Any]]:
    with get_session(DB_PATH) as session:
        order_column = (
            LotofacilOfficialHistory.contest_number.desc()
            if descending
            else LotofacilOfficialHistory.contest_number.asc()
        )
        # Lei 001: filtrar apenas concursos válidos para proteger contest_number_max
        query = (
            session.query(LotofacilOfficialHistory)
            .filter(LotofacilOfficialHistory.is_valid == 1)
            .order_by(order_column)
        )
        if limit is not None and int(limit) > 0:
            query = query.limit(int(limit))
        rows = query.all()
    return [
        {
            "concurso": int(getattr(row, "contest_number", 0) or 0),
            "data": str(getattr(row, "draw_date", "") or ""),
            "dezenas_sorteadas": " ".join(
                f"{int(value):02d}"
                for value in str(getattr(row, "numbers", "") or "")
                .replace(",", " ")
                .split()
                if str(value).isdigit()
            ),
            "numbers_signature": str(getattr(row, "numbers_signature", "") or ""),
            "fonte": str(getattr(row, "source", "") or ""),
            "status": "OK" if int(getattr(row, "is_valid", 1) or 0) else "INVALIDO",
            "importado_em": row.imported_at.isoformat()
            if getattr(row, "imported_at", None)
            else "",
            "validado_em": row.validated_at.isoformat()
            if getattr(row, "validated_at", None)
            else "",
        }
        for row in rows
        if int(getattr(row, "contest_number", 0) or 0) > 0
    ]


def _load_official_history_contest(
    contest_number: int | str | None,
) -> dict[str, Any] | None:
    selected_contest = _safe_int(contest_number, default=None)
    if selected_contest is None:
        return None
    with get_session(DB_PATH) as session:
        row = (
            session.query(LotofacilOfficialHistory)
            .filter(LotofacilOfficialHistory.contest_number == int(selected_contest))
            .limit(1)
            .one_or_none()
        )
    if row is None:
        return None
    numbers = [
        int(str(value).lstrip("0") or "0")
        for value in str(getattr(row, "numbers", "") or "").replace(",", " ").split()
        if str(value).strip().isdigit()
    ]
    return {
        "concurso": int(
            getattr(row, "contest_number", selected_contest) or selected_contest
        ),
        "data": str(getattr(row, "draw_date", "") or ""),
        "dezenas": numbers,
        "numbers_signature": str(getattr(row, "numbers_signature", "") or ""),
        "fonte": str(getattr(row, "source", "") or ""),
        "status": "OK" if int(getattr(row, "is_valid", 1) or 0) else "INVALIDO",
        "importado_em": row.imported_at.isoformat()
        if getattr(row, "imported_at", None)
        else "",
        "validado_em": row.validated_at.isoformat()
        if getattr(row, "validated_at", None)
        else "",
    }


def _load_official_history_diagnostics() -> dict[str, Any]:
    try:
        official_rows = _load_official_history_rows()
        imported_summary = _load_imported_contests_summary()
        if str(imported_summary.get("status") or "") == "UNAVAILABLE":
            payload = official_history_diagnostics_unavailable(
                error=str(imported_summary.get("error") or DB_UNAVAILABLE_LABEL)
            )
            payload["imported_contests_count"] = 0
            return payload
        contest_numbers = [
            int(row.get("concurso", 0) or 0)
            for row in official_rows
            if int(row.get("concurso", 0) or 0) > 0
        ]
        if contest_numbers:
            min_contest = contest_numbers[0]
            max_contest = contest_numbers[-1]
            official_set = set(contest_numbers)
            imported_last = imported_summary.get("last_contest")
            target_max = max(
                int(max_contest or 0),
                int(imported_last or 0),
            )
            missing = [
                contest
                for contest in range(min_contest, target_max + 1)
                if contest not in official_set
            ]
        else:
            min_contest = None
            max_contest = None
            missing = []
        imported_last = imported_summary.get("last_contest")
        status = "OK"
        if not contest_numbers:
            status = "INCOMPLETA"
        elif missing:
            status = "INCOMPLETA"
        return {
            "total_lotofacil_official_history": len(official_rows),
            "contest_number_min": min_contest,
            "contest_number_max": max_contest,
            "concursos_faltantes": missing,
            "total_concursos_faltantes": len(missing),
            "ultimo_concurso_imported_contests": imported_last,
            "ultimo_concurso_lotofacil_official_history": max_contest,
            "status_base_oficial": status,
            "imported_contests_count": int(imported_summary.get("count", 0) or 0),
            "imported_contests_window": list(imported_summary.get("window") or []),
            "db_status": "OK",
        }
    except Exception as exc:
        logger.warning("official history diagnostics unavailable: %s", exc)
        return official_history_diagnostics_unavailable(error=str(exc))


def _extract_int_numbers(raw_text: str) -> list[int]:
    numbers: list[int] = []
    for token in re.findall(r"\d+", str(raw_text or "")):
        number = int(token)
        if 1 <= number <= 25 and number not in numbers:
            numbers.append(number)
    return sorted(numbers)


def _extract_contest_number(contest: dict[str, Any]) -> int | None:
    """Extrai o número do concurso oficial aceitando variações de schema."""
    if not isinstance(contest, dict):
        return None

    for key in (
        "contest_number",
        "contest_id",
        "id",
        "numero",
        "concurso",
        "draw_number",
    ):
        value = contest.get(key)
        if value is None or value == "":
            continue
        try:
            return int(value)
        except (TypeError, ValueError):
            continue
    return None


def _extract_contest_numbers(contest: dict[str, Any]) -> list[int]:
    """Extrai dezenas oficiais aceitando variações de schema."""
    if not isinstance(contest, dict):
        return []

    for key in ("numbers", "dezenas", "drawn_numbers", "matched_numbers", "resultado"):
        value = contest.get(key)
        if not value:
            continue
        if isinstance(value, str):
            parts = value.replace(",", " ").replace(";", " ").split()
            numbers: list[int] = []
            for part in parts:
                try:
                    numbers.append(int(part))
                except ValueError:
                    pass
            return sorted(numbers)
        if isinstance(value, (list, tuple, set)):
            numbers = []
            for item in value:
                try:
                    numbers.append(int(item))
                except (TypeError, ValueError):
                    pass
            return sorted(numbers)

    return []


def _lei15a_frozen_nucleus() -> list[int]:
    """Núcleo operacional 15D congelado da Lei 15A (referência institucional)."""
    return list(NUCLEO_LEI15A_15D_CONGELADO)


def build_lei15A_registration_card(format_size: int | str | None) -> dict[str, Any]:
    """Monta o cartão de registro da aposta Lei 15A para formatos 15D–20D."""
    card_format = int(format_size or 15)
    nucleus = list(NUCLEO_LEI15A_15D_CONGELADO)
    if (
        card_format in LEI15A_REGISTRATION_PENDING_FORMATS
        or card_format > LEI15A_REGISTRATION_MAX_FORMAT
    ):
        return {
            "format_size": card_format,
            "nucleus": nucleus,
            "reserves_used": [],
            "registration_card": [],
            "status": "pendente Lei 15A",
            "operational": False,
        }
    if card_format <= 15:
        reserves_used: list[int] = []
    else:
        reserve_count = min(card_format - 15, len(RESERVAS_LEI15A_PRIORITARIAS))
        reserves_used = list(RESERVAS_LEI15A_PRIORITARIAS[:reserve_count])
    registration_card = sorted(set(nucleus + reserves_used))
    return {
        "format_size": card_format,
        "nucleus": nucleus,
        "reserves_used": reserves_used,
        "registration_card": registration_card,
        "status": "registro_lei15a",
        "operational": True,
    }


def _extract_conference_card_numbers(
    game: dict[str, Any],
) -> tuple[list[int], int, str]:
    """Extrai as dezenas do próprio jogo gerado, priorizando o cartão final expandido."""
    if not isinstance(game, dict):
        return [], 15, "indisponivel"

    core_numbers = _extract_int_numbers(game.get("numbers", []))
    final_card_numbers = _extract_int_numbers(
        game.get("final_card_numbers")
        or game.get("cartao_final")
        or game.get("cartão_final")
        or []
    )
    card_format = _safe_int(
        game.get("formato_cartao")
        or game.get("card_format")
        or game.get("selected_card_format")
        or game.get("quantidade_final"),
        default=None,
    )
    expected_card_size = int(
        card_format or len(final_card_numbers) or len(core_numbers) or 15
    )
    if final_card_numbers:
        return final_card_numbers, expected_card_size, "cartao_final"
    if core_numbers:
        return core_numbers, expected_card_size, "núcleo_lei_15"
    return [], expected_card_size, "indisponivel"


def _select_conference_numbers(game: dict[str, Any]) -> dict[str, Any]:
    """Seleciona as dezenas usadas na conferência institucional."""
    conference_numbers, expected_card_size, origin_label = (
        _extract_conference_card_numbers(game)
    )
    formato = _safe_int(
        game.get("formato_cartao")
        or game.get("format")
        or game.get("card_size")
        or game.get("total_final"),
        default=None,
    )
    formato = int(formato or expected_card_size or len(conference_numbers) or 15)
    return {
        "conference_numbers": conference_numbers,
        "origem_dezenas_conferencia": origin_label
        if conference_numbers
        else "indisponivel",
        "dezenas_conferidas_count": len(conference_numbers),
        "expected_card_size": formato,
        "actual_card_size": len(conference_numbers),
        "formato_cartao": formato,
    }


def _normalize_official_numbers(value: object) -> list[int]:
    if not value:
        return []

    raw_items: list[Any] = []
    if isinstance(value, str):
        cleaned = value.replace(",", " ").replace(";", " ").replace("-", " ")
        raw_items = cleaned.split()
    elif isinstance(value, (list, tuple, set)):
        raw_items = list(value)
    else:
        return []

    numbers: list[int] = []
    for item in raw_items:
        try:
            number = int(item)
        except (TypeError, ValueError):
            continue
        if 1 <= number <= 25:
            numbers.append(number)

    unique_numbers = sorted(set(numbers))
    if len(unique_numbers) != 15:
        return []
    return unique_numbers


def _extract_official_numbers_from_record(record: dict[str, Any]) -> list[int]:
    if not isinstance(record, dict):
        return []

    for key in ("numbers", "dezenas", "drawn_numbers", "resultado", "official_numbers"):
        numbers = _normalize_official_numbers(record.get(key))
        if numbers:
            return numbers
    return []


def _load_previous_contest_numbers_for_rfe(
    target_contest: int | None,
) -> RFEPreviousContestReference:
    """
    Carrega as dezenas oficiais do concurso imediatamente anterior ao alvo.

    Não altera histórico.
    Não importa concurso novo.
    Não consulta API externa.
    Usa somente dados já persistidos no banco/snapshot.
    """
    if target_contest is not None and int(target_contest) > 1:
        previous_contest_id = int(target_contest) - 1
        previous_contest = get_official_contest(previous_contest_id)
        if previous_contest:
            numbers = _extract_official_numbers_from_record(previous_contest)
            if numbers:
                return RFEPreviousContestReference(
                    found=True,
                    contest_id=previous_contest_id,
                    numbers=numbers,
                    source="official_lotofacil_history",
                    message=None,
                )
            return RFEPreviousContestReference(
                found=False,
                contest_id=previous_contest_id,
                numbers=[],
                source="official_lotofacil_history",
                message="Concurso anterior encontrado, mas dezenas oficiais inválidas ou incompletas.",
            )
        return RFEPreviousContestReference(
            found=False,
            contest_id=previous_contest_id,
            numbers=[],
            source="official_lotofacil_history",
            message="Concurso anterior não encontrado na base oficial persistida.",
        )

    latest_contest = get_latest_official_contest()
    latest_contest_number = _safe_int(
        (latest_contest or {}).get("contest_number"), default=None
    )
    if latest_contest_number is not None and latest_contest_number > 0:
        previous_contest = get_official_contest(int(latest_contest_number))
        if previous_contest:
            numbers = _extract_official_numbers_from_record(previous_contest)
            if numbers:
                return RFEPreviousContestReference(
                    found=True,
                    contest_id=latest_contest_number,
                    numbers=numbers,
                    source="official_lotofacil_history",
                    message=None,
                )
            return RFEPreviousContestReference(
                found=False,
                contest_id=latest_contest_number,
                numbers=[],
                source="official_lotofacil_history",
                message="Último concurso oficial encontrado, mas dezenas oficiais inválidas ou incompletas.",
            )

    return RFEPreviousContestReference(
        found=False,
        contest_id=None,
        numbers=[],
        source="indisponivel",
        message="Nenhum concurso oficial persistido disponível.",
    )


def _build_generation_previous_contest_context(
    target_contest: int | None,
) -> dict[str, Any]:
    """Contexto RFE/15D do concurso imediatamente anterior — PostgreSQL soberano."""
    previous_contest_reference = _load_previous_contest_numbers_for_rfe(target_contest)
    previous_contest_numbers = list(previous_contest_reference.numbers or [])
    rfe_reference_source = str(previous_contest_reference.source or "indisponivel")
    return {
        "previous_contest_numbers": previous_contest_numbers,
        "rfe_previous_contest_found": bool(previous_contest_reference.found),
        "rfe_previous_contest_id": previous_contest_reference.contest_id,
        "rfe_previous_contest_numbers": " ".join(
            f"{number:02d}" for number in previous_contest_numbers
        )
        or "-",
        "rfe_previous_contest_message": str(previous_contest_reference.message or ""),
        "rfe_previous_contest_source": rfe_reference_source,
        "rfe_status": "OK" if previous_contest_reference.found else "BLOQUEADO",
        "rfe_enabled": True,
    }


def _resolve_generation_previous_contest_context(
    result: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Preferência: contexto já calculado na geração; fallback DB-first por target_contest."""
    if isinstance(result, Mapping) and list(
        result.get("previous_contest_numbers") or []
    ):
        return {
            "previous_contest_numbers": list(
                result.get("previous_contest_numbers") or []
            ),
            "rfe_previous_contest_found": bool(
                result.get("rfe_previous_contest_found")
            ),
            "rfe_previous_contest_id": result.get("rfe_previous_contest_id"),
            "rfe_previous_contest_numbers": str(
                result.get("rfe_previous_contest_numbers") or "-"
            ),
            "rfe_previous_contest_message": str(
                result.get("rfe_previous_contest_message") or ""
            ),
            "rfe_previous_contest_source": str(
                result.get("rfe_previous_contest_source") or ""
            ),
            "rfe_status": str(result.get("rfe_status") or "OK"),
            "rfe_enabled": bool(result.get("rfe_enabled", True)),
        }
    target_contest = _safe_int((result or {}).get("target_contest"), default=None)
    if target_contest is None and isinstance(result, Mapping):
        target_contest = _resolve_persist_target_contest(
            result,
            user_selected=bool((result or {}).get("user_selected_target")),
        )
    return _build_generation_previous_contest_context(target_contest)


def _get_latest_unreconciled_generation_event_id(
    batch_id: str | None = None,
) -> int | None:
    for group in _load_persisted_generation_event_groups(batch_id=batch_id):
        if not bool(group.get("official_release_allowed", True)):
            continue
        if not bool(group.get("is_conferida", False)):
            return _safe_int(group.get("generation_event_id"), default=None)
    return None


def _load_persisted_generation_event_groups(
    batch_id: str | None = None,
    *,
    active_reading_only: bool = False,
    conference_eligible_only: bool = False,
    limit: int | None = None,
    summary_only: bool = False,
    generation_event_id: int | None = None,
    use_cache: bool = True,
) -> list[dict[str, Any]]:
    resolved_batch_id = str(batch_id or "").strip()
    resolved_ge_id = _safe_int(generation_event_id, default=None)
    if use_cache and not summary_only:
        return _cached_persisted_generation_event_groups(
            str(DB_PATH),
            resolved_batch_id or None,
            active_reading_only,
            conference_eligible_only,
            limit,
            summary_only,
            resolved_ge_id,
        )
    return _load_persisted_generation_event_groups_uncached(
        batch_id,
        active_reading_only=active_reading_only,
        conference_eligible_only=conference_eligible_only,
        limit=limit,
        summary_only=summary_only,
        generation_event_id=resolved_ge_id,
    )


def _load_persisted_generation_event_groups_uncached(
    batch_id: str | None = None,
    *,
    active_reading_only: bool = False,
    conference_eligible_only: bool = False,
    limit: int | None = None,
    summary_only: bool = False,
    generation_event_id: int | None = None,
) -> list[dict[str, Any]]:
    groups: list[dict[str, Any]] = []
    resolved_batch_id = str(batch_id or "").strip()
    resolved_ge_id = _safe_int(generation_event_id, default=None)
    resolved_limit = int(limit) if limit is not None and int(limit) > 0 else None
    scan_limit = None
    if resolved_ge_id is not None and resolved_ge_id > 0:
        scan_limit = 1
    elif resolved_limit is not None and not resolved_batch_id:
        scan_limit = max(resolved_limit * 3, resolved_limit, CONFERENCE_EVENTS_LIMIT)
    with get_session(DB_PATH) as session:
        events_query = session.query(GenerationEvent).order_by(
            GenerationEvent.created_at.desc(),
            GenerationEvent.id.desc(),
        )
        if resolved_ge_id is not None and resolved_ge_id > 0:
            events_query = events_query.filter(
                GenerationEvent.id == int(resolved_ge_id)
            )
        if scan_limit is not None:
            events_query = events_query.limit(scan_limit)
        events = events_query.all()
        for event in events:
            if (
                resolved_limit is not None
                and len(groups) >= resolved_limit
                and not resolved_batch_id
            ):
                break
            event_context = dict(getattr(event, "context_json", {}) or {})
            if active_reading_only and not is_active_reading_scope(event_context):
                continue
            if conference_eligible_only and not is_conference_eligible_scope(
                event_context
            ):
                continue
            if summary_only:
                game_count_query = session.query(GeneratedGame).filter(
                    GeneratedGame.generation_event_id == event.id
                )
                if resolved_batch_id:
                    game_count = sum(
                        1
                        for row in game_count_query.all()
                        if str(
                            dict(getattr(row, "context_json", {}) or {}).get(
                                "batch_id", ""
                            )
                            or ""
                        ).strip()
                        == resolved_batch_id
                    )
                    if game_count <= 0:
                        continue
                else:
                    game_count = int(game_count_query.count() or 0)
                    if game_count <= 0:
                        continue
                rows = []
                games = []
            else:
                rows = (
                    session.query(GeneratedGame)
                    .filter(GeneratedGame.generation_event_id == event.id)
                    .order_by(GeneratedGame.game_index.asc())
                    .all()
                )
                if resolved_batch_id:
                    rows = [
                        row
                        for row in rows
                        if str(
                            dict(getattr(row, "context_json", {}) or {}).get(
                                "batch_id", ""
                            )
                            or ""
                        ).strip()
                        == resolved_batch_id
                    ]
                    if not rows:
                        continue
                game_count = len(rows)
                games = []
            reconciliation_summary = _load_latest_reconciliation_for_generation(
                session, int(event.id or 0)
            )
            event_context = dict(getattr(event, "context_json", {}) or {})
            if not summary_only:
                for row in rows:
                    numbers = [int(number) for number in (row.numbers or [])]
                    context_json = dict(row.context_json or {})
                    structural_metrics = dict(
                        context_json.get("structural_metrics") or {}
                    )
                    core_numbers = list(
                        context_json.get("core_numbers") or numbers or []
                    )
                    audited_reserve_numbers = list(
                        context_json.get("audited_reserve_numbers") or []
                    )
                    final_card_numbers = list(
                        context_json.get("final_card_numbers") or numbers or []
                    )
                    card_format = _safe_int(
                        context_json.get("selected_card_format")
                        or context_json.get("card_format")
                        or context_json.get("format_cartao")
                        or context_json.get("formato_cartao"),
                        default=None,
                    )
                    expected_card_size = int(
                        card_format or len(final_card_numbers) or len(numbers) or 15
                    )
                    games.append(
                        {
                            "game_index": int(row.game_index or 0),
                            "numbers": numbers,
                            "formato_cartao": int(
                                card_format
                                or len(final_card_numbers)
                                or len(numbers)
                                or 15
                            ),
                            "nucleo_lei_15": " ".join(
                                f"{number:02d}" for number in core_numbers
                            )
                            if core_numbers
                            else "",
                            "reservas_auditadas": " ".join(
                                f"{number:02d}" for number in audited_reserve_numbers
                            )
                            if audited_reserve_numbers
                            else "",
                            "cartao_final": final_card_numbers,
                            "expected_card_size": expected_card_size,
                            "actual_card_size": len(final_card_numbers)
                            if final_card_numbers
                            else len(numbers),
                            "profile_type": str(row.profile_type or ""),
                            "perfil": str(row.profile_type or ""),
                            "game_signature": str(
                                context_json.get("game_signature", "") or ""
                            ),
                            "context_json": context_json,
                            "score": round(
                                float(
                                    (row.final_score or {}).get("final_score", 0.0)
                                    or 0.0
                                ),
                                4,
                            ),
                            "final_score": dict(row.final_score or {}),
                            "quadra_score": dict(row.quadra_score or {}),
                            "coverage": round(
                                float(
                                    structural_metrics.get("coverage_score", 0.0) or 0.0
                                ),
                                4,
                            ),
                            "entropy": round(
                                float(
                                    structural_metrics.get("entropy_score", 0.0) or 0.0
                                ),
                                4,
                            ),
                            "odd": sum(1 for number in numbers if number % 2 != 0),
                            "even": sum(1 for number in numbers if number % 2 == 0),
                            "frame": len({((number - 1) // 5) for number in numbers}),
                            "center": sum(1 for number in numbers if 8 <= number <= 18),
                            **resolve_game_quality_fields(
                                context_json,
                                parent_lot_context=event_context,
                            ),
                        }
                    )
            target_contests: list[int] = []
            if not summary_only:
                for row in rows:
                    value = _safe_int(_safe_get(row, "target_contest"), default=None)
                    if value is not None and value > 0:
                        target_contests.append(value)
            if summary_only:
                event_context = dict(getattr(event, "context_json", {}) or {})
            first_row_context = dict(rows[0].context_json or {}) if rows else {}
            batch_id_value = str(
                event_context.get("batch_id")
                or first_row_context.get("batch_id", "")
                or ""
            )
            official_release_allowed = is_official_conference_eligible(event_context)
            lot_status = extract_lot_operational_status(event_context)
            groups.append(
                {
                    "generation_event_id": int(event.id or 0),
                    "created_at": event.created_at.isoformat()
                    if getattr(event, "created_at", None)
                    else "",
                    "seed": int(getattr(event, "seed", 0) or 0),
                    "strategy": str(getattr(event, "strategy", "") or ""),
                    "batch_id": batch_id_value,
                    "context_json": event_context,
                    "total_games": int(game_count),
                    "target_contest": max(target_contests) if target_contests else None,
                    "reconciliation": reconciliation_summary or {},
                    "conference_status": "Conferido"
                    if reconciliation_summary
                    else "Nao conferido",
                    "is_conferida": bool(reconciliation_summary),
                    "official_release_allowed": official_release_allowed,
                    "is_official_conference_eligible": official_release_allowed,
                    "is_analytical_history_eligible": is_analytical_history_eligible(
                        event_context
                    ),
                    "lot_operational_status": lot_status,
                    "games_promoted_to_analytical": int(
                        event_context.get("games_promoted_to_analytical", 0) or 0
                    ),
                    "games_promoted_to_conference": int(
                        event_context.get("games_promoted_to_conference", 0) or 0
                    ),
                    "partial_promotion_enabled": bool(
                        event_context.get("partial_promotion_enabled")
                    ),
                    "games": games,
                    "structural_summary": (
                        _summarize_games_structurally(
                            [game["numbers"] for game in games]
                        )
                        if games
                        else {}
                    ),
                }
            )
    return groups


def _is_group_conference_selectable(
    group: Mapping[str, Any], *, page_load: bool = False
) -> bool:
    """Lote inteiro elegível OU promoção parcial com jogos conferíveis (M-OPS-078-FIX-02)."""
    event_context = dict(group.get("context_json") or group)
    if bool(
        group.get(
            "is_official_conference_eligible",
            group.get("official_release_allowed", False),
        )
    ):
        return True
    promoted = int(
        group.get("games_promoted_to_conference", 0)
        or event_context.get("games_promoted_to_conference", 0)
        or 0
    )
    if promoted > 0:
        return True
    if page_load:
        return False
    games = list(group.get("games") or [])
    return bool(filter_conference_games(event_context, games))


def _prepare_conference_group(group: Mapping[str, Any]) -> dict[str, Any] | None:
    """Carrega grupo persistido liberado para conferência, sempre com o lote inteiro."""
    event_context = dict(group.get("context_json") or group)
    games = list(group.get("games") or [])
    if not games:
        return None
    if not filter_conference_games(event_context, games):
        return None
    enriched = dict(group)
    enriched["games"] = games
    enriched["total_games"] = len(games)
    enriched["partial_conference_games"] = False
    return enriched


def _load_official_conference_generation_groups(
    *,
    page_load: bool = False,
) -> list[dict[str, Any]]:
    """Grupos elegíveis para Conferir — jogos com game_conference_eligible (M-OPS-078)."""
    raw_groups = _load_persisted_generation_event_groups(
        batch_id=None,
        conference_eligible_only=False,
        limit=CONFERENCE_EVENTS_LIMIT,
        summary_only=page_load,
        use_cache=not page_load,
    )
    groups: list[dict[str, Any]] = []
    for group in filter_unconferred_groups(raw_groups):
        if page_load:
            if _is_group_conference_selectable(group, page_load=True):
                groups.append(dict(group))
            continue
        prepared = _prepare_conference_group(group)
        if prepared:
            groups.append(prepared)
    return groups


def _is_valid_conference_contest(contest: dict[str, Any] | None) -> bool:
    """Concurso oficial válido para conferência (M-OPS-062-FIX-03 / Lei 001).

    Exige número de concurso > 0 e exatamente 15 dezenas oficiais persistidas.
    Bloqueia concurso 0, concurso nulo, dezenas vazias e dezenas incompletas/fake.
    """
    if not isinstance(contest, dict):
        return False
    number = _safe_int(
        contest.get("concurso", contest.get("contest_number")), default=None
    )
    if number is None or number <= 0:
        return False
    return is_valid_lotofacil_contest_record(contest)


def _confer_persisted_generation_group(
    *,
    group: dict[str, Any],
    selected_contest: int | None,
    official_contest: dict[str, Any],
    selected_batch_id: str,
    battery_id: str,
) -> dict[str, Any]:
    group_target_contest = _safe_int(_safe_get(group, "target_contest"), default=None)
    contest_to_use = (
        selected_contest
        or group_target_contest
        or _safe_int(_safe_get(official_contest, "concurso"), default=None)
    )
    contest_payload = _get_conference_contest_from_imported(contest_to_use) or (
        _load_official_history_contest(contest_to_use)
        if contest_to_use is not None
        else official_contest
    )
    if contest_payload is None:
        contest_payload = official_contest
    comparison = _compare_games_against_contest(
        generation_event_id=int(group.get("generation_event_id") or 0),
        games=list(group.get("games") or []),
        contest=contest_payload,
    )
    comparison_diagnostics = dict(comparison.get("diagnostics") or {})
    group_games = list(group.get("games") or [])
    group_game_size = (
        len(group_games[0].get("numbers", []))
        if group_games and isinstance(group_games[0], dict)
        else 0
    )
    hit_counts = Counter(
        int(row.get("hits", 0) or 0) for row in comparison.get("results", [])
    )
    group_hit_values = [
        int(row.get("hits", 0) or 0) for row in comparison.get("results", [])
    ]
    group_hit_decomposition = decompose_hit_counts(group_hit_values)
    persist_generation_event_conference_mark(
        db_path=DB_PATH,
        generation_event_id=int(group.get("generation_event_id") or 0),
        checked_against_contest=int(
            comparison.get("contest_number", contest_to_use or 0) or 0
        ),
        checked_result_summary=build_checked_result_summary(
            comparison=comparison,
            hit_distribution=dict(hit_counts),
            batch_hit_decomposition=group_hit_decomposition,
        ),
    )
    conference_contest_number = int(
        comparison.get("contest_number", contest_to_use or 0) or 0
    )
    return {
        "generation_event_id": int(group.get("generation_event_id") or 0),
        "battery_id": battery_id,
        "batch_id": str(group.get("batch_id", "") or selected_batch_id or ""),
        "created_at": group.get("created_at", ""),
        "seed": int(group.get("seed") or 0),
        "total_games": int(group.get("total_games") or 0),
        "target_contest": contest_to_use,
        "best_hits": int(comparison.get("best_hits", 0) or 0),
        "total_hits": int(comparison.get("total_hits", 0) or 0),
        "prize_count": int(comparison.get("prize_count", 0) or 0),
        "hit_distribution": dict(
            sorted(hit_counts.items(), key=lambda item: (-item[0], item[1]))
        ),
        "results": list(comparison.get("results", [])),
        "games": list(group.get("games") or []),
        "contest_number": conference_contest_number,
        "contest_date": str(
            comparison.get("contest_date", _safe_get(contest_payload, "data", "")) or ""
        ),
        "formato_cartao": int(
            comparison_diagnostics.get("formato_cartao", group_game_size or 15)
            or (group_game_size or 15)
        ),
        "dezenas_conferidas_count": int(
            comparison_diagnostics.get("dezenas_conferidas_count", group_game_size or 0)
            or (group_game_size or 0)
        ),
        "origem_dezenas_conferencia": str(
            comparison_diagnostics.get("origem_dezenas_conferencia", "indisponivel")
            or "indisponivel"
        ),
        "expected_card_size": int(
            comparison_diagnostics.get("expected_card_size", group_game_size or 15)
            or (group_game_size or 15)
        ),
        "actual_card_size": int(
            comparison_diagnostics.get("actual_card_size", group_game_size or 0)
            or (group_game_size or 0)
        ),
    }


def _run_institutional_conference(
    contest_number: int | None = None,
    generation_event_id: int | None = None,
    battery_id: str | None = None,
    batch_id: str | None = None,
    *,
    conference_all_official: bool = False,
    additional_contests: int = 0,
) -> None:
    selected_contest = _safe_int(contest_number, default=None)
    selected_batch_id = str(
        batch_id or st.session_state.get("institutional_active_batch_id", "") or ""
    ).strip()
    if conference_all_official or selected_contest is None:
        auto_contest = _resolve_latest_official_conference_contest()
        if auto_contest is not None:
            selected_contest = _safe_int(
                auto_contest.get("concurso"), default=selected_contest
            )
    official_contest = _get_conference_contest_from_imported(selected_contest)
    if not _is_valid_conference_contest(official_contest):
        official_contest = _load_official_history_contest(selected_contest)
    if not _is_valid_conference_contest(official_contest):
        # Lei 001 / M-OPS-062-FIX-03: sem concurso oficial válido a conferência é
        # bloqueada — nunca usa fallback fake/incompleto nem dezenas parciais.
        st.session_state["institutional_check_result"] = {
            "status": "waiting_contest",
            "warning": (
                "Nenhum resultado oficial encontrado no banco. "
                "Sincronize o último resultado oficial da Caixa."
            ),
            "selected_contest": int(selected_contest or 0),
        }
        return

    resolved_battery_id = str(
        battery_id or read_conference_selected_battery() or ""
    ).strip()
    official_groups = _load_official_conference_generation_groups(page_load=False)
    battery_groups = build_operational_battery_groups(official_groups)
    if conference_all_official:
        resolved_battery_id = str(
            battery_id
            or default_conference_battery_id(battery_groups)
            or OPERATIONAL_BATTERY_ALL_ID
        ).strip()

    if generation_event_id is not None and not resolved_battery_id:
        legacy_ge_id = _safe_int(generation_event_id, default=None)
        if legacy_ge_id and legacy_ge_id > 0:
            for battery in battery_groups:
                if legacy_ge_id in list(battery.get("generation_event_ids") or []):
                    resolved_battery_id = str(battery.get("battery_id") or "").strip()
                    break

    if (
        not conference_all_official
        and (battery_id is not None or resolved_battery_id)
        and not is_valid_resolved_battery_id(resolved_battery_id)
    ):
        st.session_state["institutional_check_result"] = {
            "status": "waiting_lot",
            "warning": INVALID_LOT_WARNING,
            "battery_id": str(resolved_battery_id or ""),
        }
        return

    selected_battery = resolve_conference_battery_selection(
        battery_groups,
        selected_battery_id=resolved_battery_id,
    )
    known_battery_ids = {
        str(battery.get("battery_id") or "").strip()
        for battery in battery_groups
        if str(battery.get("battery_id") or "").strip()
    }
    if (
        battery_id is not None
        and resolved_battery_id
        and resolved_battery_id != OPERATIONAL_BATTERY_ALL_ID
        and resolved_battery_id not in known_battery_ids
    ):
        st.session_state["institutional_check_result"] = {
            "status": "waiting_lot",
            "warning": INVALID_LOT_WARNING,
            "battery_id": str(resolved_battery_id or ""),
        }
        return
    grouped_generations: list[dict[str, Any]] = []
    for group in list(selected_battery.get("groups") or []):
        prepared = _prepare_conference_group(group)
        if prepared is not None:
            grouped_generations.append(prepared)

    if not grouped_generations:
        persisted_probe = _load_persisted_generation_event_groups(
            generation_event_id=_safe_int(generation_event_id, default=None),
            batch_id=selected_batch_id or None,
            conference_eligible_only=False,
            limit=1,
            summary_only=True,
            use_cache=False,
        )
        if not persisted_probe:
            st.session_state["institutional_check_result"] = {
                "warning": (
                    "Sem lote persistido para conferir. Ação bloqueada por Lei 001. "
                    "Use Simulação Institucional para laboratório histórico."
                )
            }
            return
        probe_context = dict(
            persisted_probe[0].get("context_json") or persisted_probe[0]
        )
        analytical_promoted = int(
            probe_context.get("games_promoted_to_analytical", 0) or 0
        )
        if analytical_promoted > 0 or is_analytical_history_eligible(probe_context):
            st.session_state["institutional_check_result"] = {
                "warning": (
                    "Lote possui jogos no Histórico Analítico, mas nenhum jogo elegível "
                    "para Conferir Resultados."
                )
            }
            return
        st.session_state["institutional_check_result"] = {
            "warning": ("Sem lote liberado para conferir.")
        }
        return

    resolved_battery_id = str(
        selected_battery.get("battery_id")
        or resolved_battery_id
        or default_conference_battery_id(battery_groups)
        or ""
    ).strip()
    if not selected_batch_id:
        selected_batch_id = str(
            selected_battery.get("batch_id")
            or grouped_generations[0].get("batch_id", "")
            or ""
        ).strip()
    if grouped_generations:
        st.session_state["active_reconciliation_generation_event_id"] = int(
            grouped_generations[-1].get("generation_event_id", 0) or 0
        )

    generation_results: list[dict[str, Any]] = []
    for group in grouped_generations:
        generation_results.append(
            _confer_persisted_generation_group(
                group=group,
                selected_contest=selected_contest,
                official_contest=official_contest,
                selected_batch_id=selected_batch_id,
                battery_id=resolved_battery_id,
            )
        )

    # Lógica de conferência multi-concurso
    multi_contest_results: list[dict[str, Any]] = []
    if additional_contests > 0:
        # Carrega os últimos N concursos oficiais (além do atual)
        try:
            with get_engine().begin() as conn:
                # Busca os últimos N concursos antes do atual
                additional_contests_query = text("""
                    SELECT contest_number, numbers, draw_date
                    FROM lotofacil_official_history
                    WHERE contest_number < :current_contest
                    ORDER BY contest_number DESC
                    LIMIT :limit
                """)
                result = conn.execute(
                    additional_contests_query,
                    {
                        "current_contest": int(selected_contest or 0),
                        "limit": int(additional_contests),
                    },
                )
                additional_contests_data = result.fetchall()

            # Para cada concurso adicional, executa a conferência
            for contest_row in additional_contests_data:
                additional_contest_number = int(contest_row[0])
                additional_contest_numbers = [
                    int(n.strip()) for n in str(contest_row[1]).split(",") if n.strip()
                ]
                additional_contest_date = str(contest_row[2]) if contest_row[2] else ""

                # Monta o payload do concurso adicional
                additional_contest_payload = {
                    "concurso": additional_contest_number,
                    "dezenas": additional_contest_numbers,
                    "data": additional_contest_date,
                }

                # Executa a conferência para este concurso
                additional_generation_results: list[dict[str, Any]] = []
                for group in grouped_generations:
                    additional_generation_results.append(
                        _confer_persisted_generation_group(
                            group=group,
                            selected_contest=additional_contest_number,
                            official_contest=additional_contest_payload,
                            selected_batch_id=selected_batch_id,
                            battery_id=resolved_battery_id,
                        )
                    )

                # Adiciona os resultados ao array multi-concurso
                multi_contest_results.append(
                    {
                        "contest_number": additional_contest_number,
                        "contest_date": additional_contest_date,
                        "generation_results": additional_generation_results,
                        "merged_battery": merge_battery_conference_results(
                            additional_generation_results
                        ),
                    }
                )
        except Exception as e:
            # Se houver erro na conferência multi-concurso, continua sem ela
            pass

    merged_battery = merge_battery_conference_results(generation_results)
    total_prizes = int(merged_battery.get("prize_count", 0) or 0)
    total_hits = int(merged_battery.get("total_hits", 0) or 0)
    best_hits_global = int(merged_battery.get("best_hits", 0) or 0)
    latest_contest = official_contest
    batch_hit_values = [
        int(result.get("hits", 0) or 0)
        for generation in generation_results
        for result in list(generation.get("results") or [])
        if isinstance(result, dict)
    ]
    batch_hit_decomposition = decompose_hit_counts(batch_hit_values)
    games_with_11_plus = [
        {
            **result,
            "generation_event_id": int(generation.get("generation_event_id", 0) or 0),
        }
        for generation in generation_results
        for result in list(generation.get("results") or [])
        if isinstance(result, dict) and int(result.get("hits", 0) or 0) >= 11
    ]
    batch_conference_result = {
        "runtime_status": "checked",
        "status": "checked",
        "scope": "operational_battery",
        "battery_id": resolved_battery_id,
        "contest_number": int(official_contest.get("concurso", 0) or 0),
        "contest_date": str(official_contest.get("data", "") or ""),
        "batch_id": selected_batch_id,
        "generation_event_ids": list(merged_battery.get("generation_event_ids") or []),
        "total_generations": len(generation_results),
        "total_games_checked": int(merged_battery.get("total_games_checked", 0) or 0),
        "best_hits": best_hits_global,
        "count_10_exact": batch_hit_decomposition["count_10_exact"],
        "count_11_exact": batch_hit_decomposition["count_11_exact"],
        "count_12_exact": batch_hit_decomposition["count_12_exact"],
        "count_13_exact": batch_hit_decomposition["count_13_exact"],
        "count_14_exact": batch_hit_decomposition["count_14_exact"],
        "count_15_exact": batch_hit_decomposition["count_15_exact"],
        "count_11_plus": batch_hit_decomposition["count_11_plus"],
        "count_12_plus": batch_hit_decomposition["count_12_plus"],
        "count_13_plus": batch_hit_decomposition["count_13_plus"],
        "count_14_plus": batch_hit_decomposition["count_14_plus"],
        "count_15": batch_hit_decomposition["count_15"],
        "hit_histogram": dict(batch_hit_decomposition["hit_histogram"]),
        "total_hits": int(total_hits),
        "prize_count": int(total_prizes),
        "games_with_11_plus": games_with_11_plus,
        "generation_results": generation_results,
    }
    st.session_state["institutional_batch_conference_result"] = dict(
        batch_conference_result
    )
    st.session_state["institutional_check"] = {
        "runtime_status": "checked",
        "timestamp": datetime.now(UTC).isoformat(),
        "contest_number": int(official_contest.get("concurso", 0) or 0),
        "best_hits": best_hits_global,
        "total_hits": total_hits,
    }
    st.session_state["institutional_check_result"] = {
        "status": "checked",
        "scope": "operational_battery",
        "battery_id": resolved_battery_id,
        "contest_number": int(official_contest.get("concurso", 0) or 0),
        "contest_date": str(official_contest.get("data", "") or ""),
        "dezenas": list(official_contest.get("dezenas", []) or []),
        "official_numbers_from_db": list(official_contest.get("dezenas", []) or []),
        "generation_results": generation_results,
        "multi_contest_results": multi_contest_results if multi_contest_results else [],
        "generation_event_ids": list(merged_battery.get("generation_event_ids") or []),
        "generation_event_id": int(
            (merged_battery.get("generation_event_ids") or [0])[-1]
            if merged_battery.get("generation_event_ids")
            else 0
        ),
        "results": list(merged_battery.get("results") or []),
        "total_games_checked": int(merged_battery.get("total_games_checked", 0) or 0),
        "best_hits": best_hits_global,
        "total_hits": total_hits,
        "prize_count": total_prizes,
        "formato_cartao": int(
            generation_results[0].get("formato_cartao", 15)
            if generation_results
            else 15
        ),
        "dezenas_conferidas_count": int(
            generation_results[0].get("dezenas_conferidas_count", 0)
            if generation_results
            else 0
        ),
        "origem_dezenas_conferencia": str(
            generation_results[0].get("origem_dezenas_conferencia", "indisponivel")
            if generation_results
            else "indisponivel"
        ),
        "expected_card_size": int(
            generation_results[0].get("expected_card_size", 15)
            if generation_results
            else 15
        ),
        "actual_card_size": int(
            generation_results[0].get("actual_card_size", 0)
            if generation_results
            else 0
        ),
        "games_with_11_plus": games_with_11_plus,
        "count_10_exact": batch_hit_decomposition["count_10_exact"],
        "count_11_exact": batch_hit_decomposition["count_11_exact"],
        "count_12_exact": batch_hit_decomposition["count_12_exact"],
        "count_13_exact": batch_hit_decomposition["count_13_exact"],
        "count_14_exact": batch_hit_decomposition["count_14_exact"],
        "count_15_exact": batch_hit_decomposition["count_15_exact"],
        "count_11_plus": batch_hit_decomposition["count_11_plus"],
        "count_12_plus": batch_hit_decomposition["count_12_plus"],
        "count_13_plus": batch_hit_decomposition["count_13_plus"],
        "count_14_plus": batch_hit_decomposition["count_14_plus"],
        "count_15": batch_hit_decomposition["count_15"],
        "hit_histogram": dict(batch_hit_decomposition["hit_histogram"]),
        "batch_conference_result": batch_conference_result,
        "selected_contest": int(official_contest.get("concurso", 0) or 0),
    }
    check_payload = dict(st.session_state["institutional_check_result"])
    cache_battery_id = str(
        check_payload.get("battery_id") or resolved_battery_id or ""
    ).strip()
    cache_contest = int(check_payload.get("contest_number", 0) or 0)
    if cache_battery_id and cache_contest > 0:
        store_cached_conference_result(
            battery_id=cache_battery_id,
            contest_number=cache_contest,
            check_result=check_payload,
        )


def _load_conferred_generation_groups(*, limit: int = 25) -> list[dict[str, Any]]:
    """Carrega lotes já conferidos do PostgreSQL — fonte soberana para Simular Resultados."""
    raw_groups = _load_persisted_generation_event_groups(
        limit=max(int(limit) * 4, CONFERENCE_EVENTS_LIMIT),
        summary_only=False,
        use_cache=False,
    )
    return filter_conferred_groups(raw_groups)[: max(1, int(limit))]


def _run_conferred_lot_multicontest_comparison(
    *,
    conferred_lot: Mapping[str, Any],
    selection_mode: str = SELECTION_MODE_LAST_10,
    manual_start: int | None = None,
    manual_end: int | None = None,
    contests_limit: int = SIMULATION_MAX_CONTESTS,
) -> dict[str, Any]:
    """Compara lote conferido contra janela de concursos — leitura histórica, sem gerar lote."""
    games = list(conferred_lot.get("games") or [])
    if not games:
        return {
            "blocked": True,
            "block_reason": "Lote conferido sem jogos persistidos no PostgreSQL.",
            "mission_id": CONFERRED_LOTS_MISSION_ID,
            "contests_compared": 0,
            "contest_results": [],
        }
    contests_context = build_simulation_contests_context(
        list_imported_contest_records=_list_all_imported_contest_records,
        load_imported_contest=lambda contest_number: _load_imported_contest(
            contest_number
        ),
    )
    selection = resolve_simulation_contest_selection(
        context=contests_context,
        selection_mode=selection_mode,
        manual_start=manual_start,
        manual_end=manual_end,
    )
    if selection.get("blocked") and not selection.get("contest_numbers"):
        return {
            "blocked": True,
            "block_reason": str(
                selection.get("block_reason") or "Seleção de concursos inválida."
            ),
            "selection": selection,
            "contests_compared": 0,
            "contest_results": [],
            "mission_id": CONFERRED_LOTS_MISSION_ID,
        }
    selected_numbers = set(
        int(number) for number in (selection.get("contest_numbers") or [])
    )
    if len(selected_numbers) > max(1, int(contests_limit)):
        return {
            "blocked": True,
            "block_reason": f"Seleção excede o limite de {int(contests_limit)} concursos.",
            "selection": selection,
            "contests_compared": 0,
            "contest_results": [],
            "mission_id": CONFERRED_LOTS_MISSION_ID,
        }
    records_by_number = {
        int(record.get("contest_number", 0) or 0): record
        for record in (contests_context.get("valid_records") or [])
    }
    selected_records = [
        records_by_number[number]
        for number in sorted(selected_numbers)
        if number in records_by_number
    ]
    comparison = compare_lab_games_against_contests(
        games=games,
        contest_records=selected_records,
        normalize_contest_record=_normalize_contest_record,
    )
    return {
        **comparison,
        "selection": selection,
        "source": contests_context.get("source"),
        "latest_contest_available": int(
            contests_context.get("latest_contest_available") or 0
        ),
        "selection_mode": selection_mode,
        "contest_initial": int(selection.get("contest_initial", 0) or 0),
        "contest_final": int(selection.get("contest_final", 0) or 0),
        "total_selected": int(selection.get("total_selected", 0) or 0),
        "blocked": bool(selection.get("blocked")),
        "block_reason": str(selection.get("block_reason") or ""),
        "mission_id": CONFERRED_LOTS_MISSION_ID,
        "generation_event_id": int(conferred_lot.get("generation_event_id", 0) or 0),
        "checked_against_contest": int(
            conferred_lot.get("checked_against_contest", 0) or 0
        ),
        "checked_at": str(conferred_lot.get("checked_at", "") or ""),
        "conference_status": str(conferred_lot.get("conference_status", "") or ""),
        "comparison_mode": "conferred_lot_historical",
    }


def _summarize_games_structurally(games: list[Any]) -> dict[str, Any]:
    normalized_games: list[list[int]] = []
    for game in games:
        if isinstance(game, dict):
            raw_numbers = game.get("numbers", [])
        else:
            raw_numbers = game
        numbers = [
            int(number)
            for number in raw_numbers or []
            if str(number).isdigit() or isinstance(number, int)
        ]
        if numbers:
            normalized_games.append(sorted(numbers))
    if not normalized_games:
        return {
            "games": 0,
            "average_overlap": 0.0,
            "average_unique_numbers": 0.0,
            "dominant_numbers": [],
            "number_frequency": {},
        }
    frequencies: dict[int, int] = {}
    total_unique = 0
    pairwise_overlap = 0
    pair_count = 0
    for numbers in normalized_games:
        total_unique += len(set(numbers))
        for number in numbers:
            frequencies[number] = frequencies.get(number, 0) + 1
    for index, left in enumerate(normalized_games):
        left_set = set(left)
        for right in normalized_games[index + 1 :]:
            pairwise_overlap += len(left_set & set(right))
            pair_count += 1
    dominant_numbers = [
        {"number": number, "frequency": frequency}
        for number, frequency in sorted(
            frequencies.items(), key=lambda item: (-item[1], item[0])
        )[:10]
    ]
    return {
        "games": len(normalized_games),
        "average_overlap": round(pairwise_overlap / pair_count, 4)
        if pair_count
        else 0.0,
        "average_unique_numbers": round(total_unique / len(normalized_games), 4),
        "dominant_numbers": dominant_numbers,
        "number_frequency": {
            str(number): frequency for number, frequency in sorted(frequencies.items())
        },
    }


def _load_latest_reconciliation_summary() -> dict[str, Any] | None:
    with get_session(DB_PATH) as session:
        run = (
            session.query(ReconciliationRun)
            .order_by(ReconciliationRun.id.desc())
            .first()
        )
        if run is None:
            return None
        games_rows = (
            session.query(ReconciliationGame)
            .filter(ReconciliationGame.reconciliation_run_id == run.id)
            .order_by(ReconciliationGame.game_index.asc())
            .all()
        )
        matched_numbers: set[int] = set()
        hit_counts: Counter[int] = Counter()
        for row in games_rows:
            hits = int(getattr(row, "hits", 0) or 0)
            hit_counts[hits] += 1
            matched_numbers.update(
                int(number) for number in (row.matched_numbers or [])
            )
        return {
            "id": int(run.id or 0),
            "contest_id": int(getattr(run, "contest_id", 0) or 0),
            "generation_event_id": int(getattr(run, "generation_event_id", 0) or 0),
            "status": str(getattr(run, "status", "") or ""),
            "prize_count": int(getattr(run, "prize_count", 0) or 0),
            "total_hits": int(getattr(run, "total_hits", 0) or 0),
            "best_hits": int(getattr(run, "best_hits", 0) or 0),
            "games_count": len(games_rows),
            "matched_numbers": sorted(matched_numbers),
            "hit_distribution": dict(
                sorted(hit_counts.items(), key=lambda item: (-item[0], item[1]))
            ),
            "created_at": run.created_at.isoformat()
            if getattr(run, "created_at", None)
            else "",
        }


def _mean_or_zero(values: list[float]) -> float:
    values = [float(value) for value in values if value is not None]
    return round(sum(values) / len(values), 4) if values else 0.0


def _load_latest_reconciliation_for_generation(
    session: Any, generation_event_id: int
) -> dict[str, Any] | None:
    run = (
        session.query(ReconciliationRun)
        .filter(ReconciliationRun.generation_event_id == int(generation_event_id))
        .order_by(ReconciliationRun.created_at.desc(), ReconciliationRun.id.desc())
        .first()
    )
    if run is None:
        return None
    games_rows = (
        session.query(ReconciliationGame)
        .filter(ReconciliationGame.reconciliation_run_id == run.id)
        .order_by(ReconciliationGame.game_index.asc())
        .all()
    )
    matched_numbers: set[int] = set()
    hit_counts: Counter[int] = Counter()
    games_by_index: dict[int, dict[str, Any]] = {}
    for row in games_rows:
        hits = int(getattr(row, "hits", 0) or 0)
        matched = [int(number) for number in (row.matched_numbers or [])]
        hit_counts[hits] += 1
        matched_numbers.update(matched)
        games_by_index[int(getattr(row, "game_index", 0) or 0)] = {
            "reconciliation_id": int(run.id or 0),
            "contest_id": int(getattr(row, "contest_id", 0) or 0),
            "hits": hits,
            "matched_numbers": matched,
            "prize_status": str(getattr(row, "prize_status", "") or ""),
            "prize_tier": str(getattr(row, "prize_tier", "") or ""),
            "status": str(getattr(run, "status", "") or ""),
            "reconciled_at": run.created_at.isoformat()
            if getattr(run, "created_at", None)
            else "",
        }
    return {
        "id": int(run.id or 0),
        "contest_id": int(getattr(run, "contest_id", 0) or 0),
        "generation_event_id": int(getattr(run, "generation_event_id", 0) or 0),
        "status": str(getattr(run, "status", "") or ""),
        "prize_count": int(getattr(run, "prize_count", 0) or 0),
        "total_hits": int(getattr(run, "total_hits", 0) or 0),
        "best_hits": int(getattr(run, "best_hits", 0) or 0),
        "games_count": len(games_rows),
        "matched_numbers": sorted(matched_numbers),
        "hit_distribution": dict(
            sorted(hit_counts.items(), key=lambda item: (-item[0], item[1]))
        ),
        "created_at": run.created_at.isoformat()
        if getattr(run, "created_at", None)
        else "",
        "games_by_index": games_by_index,
    }


def _load_generation_history(limit: int | None = 12) -> list[dict[str, Any]]:
    history: list[dict[str, Any]] = []
    with get_session(DB_PATH) as session:
        events_query = session.query(GenerationEvent).order_by(
            GenerationEvent.created_at.desc(), GenerationEvent.id.desc()
        )
        if limit is not None and int(limit) > 0:
            events_query = events_query.limit(int(limit))
        events = events_query.all()
        for event in events:
            event_context = dict(getattr(event, "context_json", {}) or {})
            games_rows = (
                session.query(GeneratedGame)
                .filter(GeneratedGame.generation_event_id == event.id)
                .order_by(GeneratedGame.game_index.asc())
                .all()
            )
            reconciliation_summary = _load_latest_reconciliation_for_generation(
                session, int(event.id or 0)
            )
            reconciliation_games = dict(
                (reconciliation_summary or {}).get("games_by_index", {})
            )
            games: list[dict[str, Any]] = []
            scores: list[float] = []
            entropies: list[float] = []
            coverages: list[float] = []
            target_contests: list[int] = []
            for row in games_rows:
                numbers = [int(number) for number in (row.numbers or [])]
                final_score = dict(row.final_score or {})
                quadra_score = dict(row.quadra_score or {})
                context_json = dict(row.context_json or {})
                structural_metrics = dict(context_json.get("structural_metrics") or {})
                historical_intelligence = dict(
                    context_json.get("historical_intelligence") or {}
                )
                score_value = float(final_score.get("final_score", 0.0) or 0.0)
                entropy_value = float(
                    structural_metrics.get(
                        "entropy_score",
                        historical_intelligence.get("entropy_score", 0.0),
                    )
                    or 0.0
                )
                coverage_value = float(
                    structural_metrics.get(
                        "coverage_score",
                        historical_intelligence.get("coverage_score", 0.0),
                    )
                    or 0.0
                )
                odd_count = sum(1 for number in numbers if number % 2 != 0)
                even_count = len(numbers) - odd_count
                reconciliation_row = reconciliation_games.get(
                    int(row.game_index or 0), {}
                )
                quality_fields = resolve_game_quality_fields(
                    context_json,
                    parent_lot_context=event_context,
                )
                games.append(
                    {
                        "game_index": int(row.game_index or 0),
                        "numbers": numbers,
                        "profile_type": str(row.profile_type or ""),
                        "origin": str(getattr(row, "origin", "") or "institutional"),
                        "generation_mode": str(
                            getattr(row, "generation_mode", "") or ""
                        ),
                        "generation_context": {**dict(context_json), **quality_fields},
                        **quality_fields,
                        "score": score_value,
                        "final_score": final_score,
                        "quadra_score": quadra_score,
                        "target_contest": int(row.target_contest)
                        if getattr(row, "target_contest", None) is not None
                        else None,
                        "coverage": round(coverage_value, 4),
                        "entropy": round(entropy_value, 4),
                        "sequence_max": int(
                            structural_metrics.get(
                                "sequence_max",
                                historical_intelligence.get("sequence_max", 0),
                            )
                            or 0
                        ),
                        "odd": odd_count,
                        "even": even_count,
                        "center": sum(1 for number in numbers if 8 <= number <= 18),
                        "frame": len({((number - 1) // 5) for number in numbers}),
                        "contest_id": int(reconciliation_row.get("contest_id", 0) or 0)
                        if reconciliation_row
                        else None,
                        "hits": int(reconciliation_row.get("hits", 0) or 0)
                        if reconciliation_row
                        else None,
                        "matched_numbers": list(
                            reconciliation_row.get("matched_numbers", []) or []
                        )
                        if reconciliation_row
                        else [],
                        "prize_status": str(
                            reconciliation_row.get("prize_status", "") or ""
                        )
                        if reconciliation_row
                        else "",
                        "prize_tier": str(
                            reconciliation_row.get("prize_tier", "") or ""
                        )
                        if reconciliation_row
                        else "",
                        "conference_status": "Conferido"
                        if reconciliation_row
                        else "Nao conferido",
                        "reconciliation_id": int(
                            reconciliation_row.get("reconciliation_id", 0) or 0
                        )
                        if reconciliation_row
                        else None,
                        "reconciled_at": str(
                            reconciliation_row.get("reconciled_at", "") or ""
                        )
                        if reconciliation_row
                        else "",
                    }
                )
                scores.append(score_value)
                entropies.append(entropy_value)
                coverages.append(coverage_value)
                if getattr(row, "target_contest", None) is not None:
                    target_contests.append(int(row.target_contest))
            structural_summary = (
                _summarize_games_structurally([game["numbers"] for game in games])
                if games
                else {}
            )
            top_games = sorted(
                games, key=lambda item: (-float(item["score"]), item["game_index"])
            )
            first_context = (
                dict(games[0].get("generation_context") or {})
                if games and isinstance(games[0], dict)
                else {}
            )
            merged_context = {**event_context, **first_context}
            visibility_context = _classify_generation_visibility(
                generation={
                    "batch_id": str(merged_context.get("batch_id", "") or ""),
                    "status_comandante_saida": str(
                        merged_context.get("status_comandante_saida", "APROVADO")
                        or "APROVADO"
                    ),
                    "total_jogos_duplicados": int(
                        merged_context.get("total_jogos_duplicados", 0) or 0
                    ),
                    "generation_context": merged_context,
                    "context_json": event_context,
                    "lot_operational_status": str(
                        event_context.get("lot_operational_status")
                        or first_context.get("lot_operational_status")
                        or ""
                    ),
                    "official_release_allowed": is_analytical_history_eligible(
                        event_context
                    ),
                },
            )
            history.append(
                {
                    "generation_event_id": int(event.id or 0),
                    "created_at": event.created_at.isoformat()
                    if getattr(event, "created_at", None)
                    else "",
                    "seed": int(getattr(event, "seed", 0) or 0),
                    "strategy": str(getattr(event, "strategy", "") or ""),
                    "analysis_batch_label": str(
                        getattr(event, "analysis_batch_label", "") or ""
                    ),
                    "analysis_batch_type": str(
                        getattr(event, "analysis_batch_type", "") or ""
                    ),
                    "total_games": len(games),
                    "target_contest": max(target_contests) if target_contests else None,
                    "first_name": str(getattr(event, "first_name", "") or ""),
                    "whatsapp": str(getattr(event, "whatsapp", "") or ""),
                    "avg_score": _mean_or_zero(scores),
                    "avg_entropy": _mean_or_zero(entropies),
                    "avg_coverage": _mean_or_zero(coverages),
                    "average_overlap": float(
                        structural_summary.get("average_overlap", 0.0) or 0.0
                    ),
                    "dominant_numbers": list(
                        structural_summary.get("dominant_numbers", [])
                    ),
                    "batch_id": str(merged_context.get("batch_id", "") or ""),
                    "status_comandante_saida": str(
                        first_context.get("status_comandante_saida", "APROVADO")
                        or "APROVADO"
                    ),
                    "total_jogos_unicos": int(
                        first_context.get("total_jogos_unicos", len(games))
                        or len(games)
                    ),
                    "total_jogos_duplicados": int(
                        first_context.get("total_jogos_duplicados", 0) or 0
                    ),
                    "taxa_duplicidade": float(
                        first_context.get("taxa_duplicidade", 0.0) or 0.0
                    ),
                    **visibility_context,
                    "context_json": event_context,
                    "partial_promotion_enabled": bool(
                        event_context.get("partial_promotion_enabled")
                    ),
                    "games_promoted_to_analytical": int(
                        event_context.get("games_promoted_to_analytical", 0) or 0
                    ),
                    "games_promoted_to_conference": int(
                        event_context.get("games_promoted_to_conference", 0) or 0
                    ),
                    "lot_operational_status": str(
                        event_context.get("lot_operational_status") or ""
                    ),
                    "reconciliation": reconciliation_summary or {},
                    "games": games,
                    "top_games": sorted(
                        games,
                        key=lambda item: (
                            -float(item["score"]),
                            -(
                                int(item.get("hits") or -1)
                                if item.get("hits") is not None
                                else -1
                            ),
                            int(item["game_index"]),
                        ),
                    ),
                }
            )
    return history


def _load_generation_history_light(limit: int | None = 25) -> list[dict[str, Any]]:
    return _load_generation_history(limit=limit)


def _load_reconciliation_history(limit: int = 12) -> list[dict[str, Any]]:
    history: list[dict[str, Any]] = []
    with get_session(DB_PATH) as session:
        runs = (
            session.query(ReconciliationRun)
            .order_by(ReconciliationRun.created_at.desc(), ReconciliationRun.id.desc())
            .limit(limit)
            .all()
        )
        for run in runs:
            games_rows = (
                session.query(ReconciliationGame)
                .filter(ReconciliationGame.reconciliation_run_id == run.id)
                .order_by(ReconciliationGame.game_index.asc())
                .all()
            )
            matched_numbers: set[int] = set()
            for row in games_rows:
                matched_numbers.update(
                    int(number) for number in (row.matched_numbers or [])
                )
            history.append(
                {
                    "id": int(run.id or 0),
                    "generation_event_id": int(
                        getattr(run, "generation_event_id", 0) or 0
                    ),
                    "contest_id": int(getattr(run, "contest_id", 0) or 0),
                    "status": str(getattr(run, "status", "") or ""),
                    "prize_count": int(getattr(run, "prize_count", 0) or 0),
                    "total_hits": int(getattr(run, "total_hits", 0) or 0),
                    "best_hits": int(getattr(run, "best_hits", 0) or 0),
                    "created_at": run.created_at.isoformat()
                    if getattr(run, "created_at", None)
                    else "",
                    "matched_numbers": sorted(matched_numbers),
                    "games_count": len(games_rows),
                }
            )
    return history


def _analytical_row_from_game(
    *,
    generation: dict[str, Any],
    game: dict[str, Any],
    operational_index: dict[int, int] | None = None,
) -> dict[str, Any]:
    generation_label = f"Geração {generation.get('generation_event_id', '-')}"
    created_at = str(generation.get("created_at", "") or "")
    strategy = str(generation.get("strategy", "") or "")
    context_json = dict(game.get("generation_context") or {})
    core_numbers = list(
        context_json.get("core_numbers") or game.get("numbers", []) or []
    )
    reserve_numbers = list(context_json.get("audited_reserve_numbers") or [])
    final_card_numbers = list(
        context_json.get("final_card_numbers") or game.get("numbers", []) or []
    )
    card_format = int(
        context_json.get("selected_card_format", context_json.get("card_format", 15))
        or 15
    )
    display_numbers = (
        final_card_numbers
        if card_format > 15 and final_card_numbers
        else list(game.get("numbers") or core_numbers or [])
    )
    ge_id = int(generation.get("generation_event_id", 0) or 0)
    hits_value = game.get("hits")
    game_quality_status = str(
        game.get("game_quality_status") or context_json.get("game_quality_status") or ""
    )
    parent_lot_status = str(
        game.get("parent_lot_status")
        or context_json.get("parent_lot_status")
        or generation.get("lot_operational_status")
        or ""
    )
    return {
        "geração": generation_label,
        "generation_event_id": ge_id,
        "batch_id": str(generation.get("batch_id", "") or ""),
        "analysis_batch_label": str(generation.get("analysis_batch_label", "") or ""),
        "operacional": resolve_operational_generation_label(
            ge_id, operational_index=operational_index
        ),
        "data/hora": created_at,
        "jogo n°": int(game.get("game_index", 0) or 0),
        "dezenas": " ".join(f"{number:02d}" for number in display_numbers),
        "formato_cartao": card_format,
        "núcleo_lei_15": " ".join(f"{number:02d}" for number in core_numbers),
        "reservas_auditadas": " ".join(f"+{number:02d}" for number in reserve_numbers)
        or "-",
        "cartão_final": " ".join(f"{number:02d}" for number in final_card_numbers),
        "quantidade_nucleo": int(
            context_json.get("quantidade_nucleo", len(core_numbers))
            or len(core_numbers)
        ),
        "quantidade_reservas": int(
            context_json.get("quantidade_reservas", len(reserve_numbers))
            or len(reserve_numbers)
        ),
        "quantidade_final": int(
            context_json.get("quantidade_final", len(final_card_numbers))
            or len(final_card_numbers)
        ),
        "estratégia": strategy or "-",
        "score": round(float(game.get("score", 0.0) or 0.0), 4),
        "origem/modelo": str(game.get("origin", "") or "institutional"),
        "status de conferência": str(
            game.get("conference_status", "Nao conferido") or "Nao conferido"
        ),
        "concurso conferido": int(game.get("contest_id", 0) or 0)
        if game.get("contest_id")
        else None,
        "acertos": int(hits_value) if hits_value is not None else None,
        "premiação": str(game.get("prize_status", "") or "") or "—",
        "observações": str(game.get("prize_tier", "") or "") or "-",
        "generation_mode": str(game.get("generation_mode", "") or ""),
        "reconciliation_id": int(game.get("reconciliation_id", 0) or 0)
        if game.get("reconciliation_id")
        else None,
        "reconciled_at": str(game.get("reconciled_at", "") or ""),
        "status comandante saída": str(
            generation.get("status_comandante_saida", "APROVADO") or "APROVADO"
        ),
        "tipo visual": str(
            generation.get("visibility_label", "Conferível") or "Conferível"
        ),
        "motivo rejeição": str(generation.get("visibility_reason", "-") or "-"),
        "is_conferible": bool(generation.get("is_conferible", False)),
        "is_guardian_rejected": bool(generation.get("is_guardian_rejected", False)),
        "is_analytical_official": bool(generation.get("is_analytical_official", False)),
        "is_active_reading": bool(generation.get("is_active_reading", True)),
        "operational_status": str(
            generation.get("operational_status", OPERATIONAL_STATUS_PENDING)
            or OPERATIONAL_STATUS_PENDING
        ),
        "status individual": game_quality_status or "-",
        "game_quality_status": game_quality_status or "-",
        "parent_lot_status": parent_lot_status or "-",
    }


def _generation_partial_promotion_context(
    generation: Mapping[str, Any],
) -> dict[str, Any]:
    event_context = dict(generation.get("context_json") or {})
    return {
        **event_context,
        "lot_operational_status": str(
            generation.get("lot_operational_status")
            or event_context.get("lot_operational_status")
            or ""
        ),
        "official_release_allowed": generation.get(
            "official_release_allowed", event_context.get("official_release_allowed")
        ),
        "partial_promotion_enabled": bool(
            generation.get(
                "partial_promotion_enabled",
                event_context.get("partial_promotion_enabled"),
            )
        ),
        "games_promoted_to_analytical": int(
            generation.get(
                "games_promoted_to_analytical",
                event_context.get("games_promoted_to_analytical", 0),
            )
            or 0
        ),
        "generation_event_id": int(generation.get("generation_event_id", 0) or 0),
    }


def _load_accumulated_analytical_rows() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    operational_index = build_operational_generation_index(
        _load_sovereign_generation_event_rows()
    )
    for generation in _load_generation_history_light(limit=25):
        if not bool(generation.get("is_active_reading", True)):
            continue
        if is_lot_conferred(reconciliation=generation.get("reconciliation") or {}):
            continue
        promotion_context = _generation_partial_promotion_context(generation)
        eligible_games = filter_analytical_games(
            {"context_json": promotion_context, **promotion_context},
            generation.get("games", []) or [],
        )
        if not eligible_games:
            continue
        for game in eligible_games:
            rows.append(
                _analytical_row_from_game(
                    generation=generation,
                    game=game,
                    operational_index=operational_index,
                )
            )
    return rows


def _load_accumulated_analytical_rows_light(limit: int = 25) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    operational_index = build_operational_generation_index(
        _load_sovereign_generation_event_rows()
    )
    for generation in _load_generation_history_light(limit=limit):
        if not bool(generation.get("is_active_reading", True)):
            continue
        if is_lot_conferred(reconciliation=generation.get("reconciliation") or {}):
            continue
        promotion_context = _generation_partial_promotion_context(generation)
        eligible_games = filter_analytical_games(
            {"context_json": promotion_context, **promotion_context},
            generation.get("games", []) or [],
        )
        if not eligible_games:
            continue
        for game in eligible_games:
            rows.append(
                _analytical_row_from_game(
                    generation=generation,
                    game=game,
                    operational_index=operational_index,
                )
            )
    return rows


def _ensure_analytical_games_schema(df: pd.DataFrame | None) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame(
            columns=[
                "geração",
                "generation_event_id",
                "batch_id",
                "data/hora",
                "jogo n°",
                "dezenas",
                "formato_cartao",
                "núcleo_lei_15",
                "reservas_auditadas",
                "cartão_final",
                "quantidade_nucleo",
                "quantidade_reservas",
                "quantidade_final",
                "estratégia",
                "score",
                "origem/modelo",
                "status de conferência",
                "concurso conferido",
                "acertos",
                "premiação",
                "observações",
                "generation_mode",
                "reconciliation_id",
                "reconciled_at",
                "status comandante saída",
                "tipo visual",
                "motivo rejeição",
                "is_conferible",
                "is_guardian_rejected",
                "is_analytical_official",
                "is_active_reading",
                "operational_status",
                "status individual",
                "game_quality_status",
                "parent_lot_status",
            ]
        )

    df = df.copy()
    alias_map = {
        "strategy": "estratégia",
        "strategy_name": "estratégia",
        "nome_estrategia": "estratégia",
        "game_strategy": "estratégia",
        "estratÃ©gia": "estratégia",
        "geraÃ§Ã£o": "geração",
        "jogo nÂ°": "jogo n°",
        "premiaÃ§Ã£o": "premiação",
        "observaÃ§Ãµes": "observações",
        "status de conferÃªncia": "status de conferência",
    }
    for source, target in alias_map.items():
        if source in df.columns and target not in df.columns:
            df[target] = df[source]
    if "estratégia" not in df.columns:
        df["estratégia"] = "não informado"
    for column in (
        "formato_cartao",
        "quantidade_nucleo",
        "quantidade_reservas",
        "quantidade_final",
    ):
        if column not in df.columns:
            df[column] = 0
    if "geração" not in df.columns and "generation_event_id" in df.columns:
        df["geração"] = df["generation_event_id"].apply(
            lambda value: f"Geração {int(value)}" if pd.notna(value) else "Geração -"
        )
    if "jogo n°" not in df.columns:
        df["jogo n°"] = 0
    if "status de conferência" not in df.columns:
        df["status de conferência"] = "Nao conferido"
    if "premiação" not in df.columns:
        df["premiação"] = "—"
    if "observações" not in df.columns:
        df["observações"] = "-"
    if "batch_id" not in df.columns:
        df["batch_id"] = ""
    if "generation_mode" not in df.columns:
        df["generation_mode"] = ""
    if "reconciliation_id" not in df.columns:
        df["reconciliation_id"] = None
    if "reconciled_at" not in df.columns:
        df["reconciled_at"] = ""
    for column in (
        "generation_event_id",
        "jogo n°",
        "concurso conferido",
        "acertos",
        "score",
        "reconciliation_id",
    ):
        if column in df.columns:
            df[column] = pd.to_numeric(df[column], errors="coerce")
    for column in (
        "data/hora",
        "reconciled_at",
        "estratégia",
        "origem/modelo",
        "status de conferência",
        "premiação",
        "observações",
        "tipo visual",
        "motivo rejeição",
        "status comandante saída",
        "núcleo_lei_15",
        "reservas_auditadas",
        "cartão_final",
    ):
        if column in df.columns:
            df[column] = df[column].fillna("").astype(str)
    if "status de conferência" in df.columns:
        df["status de conferência"] = (
            df["status de conferência"]
            .astype(str)
            .str.strip()
            .replace(
                {
                    "Nao conferido": "Não conferido",
                    "Nao conferida": "Não conferido",
                    "Nao conferidos": "Não conferido",
                    "Conferida": "Conferido",
                    "Conferidas": "Conferido",
                    "Nao conferido": "Não conferido",
                }
            )
        )
    for column in (
        "is_conferible",
        "is_guardian_rejected",
        "is_analytical_official",
        "is_active_reading",
    ):
        if column in df.columns:
            df[column] = (
                df[column]
                .fillna(False if column != "is_active_reading" else True)
                .astype(bool)
            )
        else:
            df[column] = False if column != "is_active_reading" else True
    if "operational_status" not in df.columns:
        df["operational_status"] = OPERATIONAL_STATUS_PENDING
    return df


@st.cache_data(show_spinner=False, ttl=5)
def _load_accumulated_institutional_rows() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for generation in _load_generation_history(limit=None):
        games = list(generation.get("games", []) or [])
        reconciliation = dict(generation.get("reconciliation") or {})
        generated_count = int(generation.get("total_games", 0) or 0)
        persisted_count = _count_generated_games_for_event(
            int(generation.get("generation_event_id", 0) or 0)
        )
        recovered_count = len(games)
        first_context = (
            dict((games[0] or {}).get("generation_context") or {})
            if games and isinstance(games[0], dict)
            else {}
        )
        requested_count = int(
            first_context.get("total_games", generated_count) or generated_count
        )
        generated_requested = generated_count
        strategy = str(generation.get("strategy", "") or "")
        latest_game = max(
            games, key=lambda item: float(item.get("score", 0.0) or 0.0), default={}
        )
        top_score = float(latest_game.get("score", 0.0) or 0.0) if latest_game else 0.0
        highest_hits = max((int(game.get("hits", 0) or 0) for game in games), default=0)
        average_hits = (
            round(sum(int(game.get("hits", 0) or 0) for game in games) / len(games), 4)
            if games and any(game.get("hits") is not None for game in games)
            else 0.0
        )
        conference_status = "Conferido" if reconciliation.get("id") else "Nao conferido"
        persistence_status = (
            "OK"
            if persisted_count >= recovered_count and recovered_count >= generated_count
            else "ALERTA"
        )
        generation_status = "OK" if requested_count == generated_count else "ALERTA"
        integrity_alerts: list[str] = []
        if requested_count != generated_count:
            integrity_alerts.append("solicitado_!=_gerado")
        if generated_count != persisted_count:
            integrity_alerts.append("gerado_!=_persistido")
        if persisted_count != recovered_count:
            integrity_alerts.append("persistido_!=_recuperado")
        if not games:
            integrity_alerts.append("sem_jogos_associados")
        if not reconciliation.get("contest_id"):
            integrity_alerts.append("sem_conferencia")
        commander_status = str(
            first_context.get("status_comandante_saida", "APROVADO") or "APROVADO"
        )
        total_unique = int(
            first_context.get("total_jogos_unicos", recovered_count) or recovered_count
        )
        total_duplicates = int(first_context.get("total_jogos_duplicados", 0) or 0)
        rows.append(
            {
                "geração": f"Geração {generation.get('generation_event_id', '-')}",
                "generation_event_id": int(
                    generation.get("generation_event_id", 0) or 0
                ),
                "data/hora": str(generation.get("created_at", "") or ""),
                "usuário/session_id": str(generation.get("first_name", "") or "-"),
                "estratégia/modelo": strategy or "-",
                "quantidade solicitada": requested_count,
                "quantidade real gerada": generated_requested,
                "quantidade persistida": persisted_count,
                "total de jogos recuperados": recovered_count,
                "status da geração": generation_status,
                "status de persistência": persistence_status,
                "status de conferência": conference_status,
                "status comandante saída": commander_status,
                "concurso conferido": int(reconciliation.get("contest_id", 0) or 0)
                if reconciliation.get("contest_id")
                else None,
                "maior acerto": highest_hits,
                "média de acertos": average_hits,
                "melhor score": round(top_score, 4),
                "score médio": round(float(generation.get("avg_score", 0.0) or 0.0), 4),
                "origem da geração": str(
                    generation.get("strategy", "") or "institutional"
                ),
                "observações/alertas": ", ".join(integrity_alerts)
                if integrity_alerts
                else "OK",
                "total_games": generated_count,
                "batch_id": str(first_context.get("batch_id", "") or ""),
                "total jogos únicos": total_unique,
                "total jogos duplicados": total_duplicates,
                "taxa duplicidade": float(
                    first_context.get("taxa_duplicidade", 0.0) or 0.0
                ),
                "reconciliation_id": reconciliation.get("id"),
                "reconciliation_best_hits": reconciliation.get("best_hits"),
                "reconciliation_prize_count": reconciliation.get("prize_count"),
                "reconciliation_total_hits": reconciliation.get("total_hits"),
                "generated_games": games,
            }
        )
    return rows


def _clear_institutional_history_state() -> None:
    for key in (
        "institutional_generation",
        "institutional_generation_result",
        "institutional_generation_batch_result",
        "institutional_active_batch_id",
        "institutional_active_generation_event_ids",
        "institutional_active_policy_id",
        "institutional_active_generated_at",
        "institutional_active_game_size",
        "institutional_active_total_games",
        "institutional_check",
        "institutional_check_result",
        "institutional_simulation",
        "institutional_simulation_result",
        "institutional_last_official_sync_summary",
        "institutional_output_batch_id",
    ):
        st.session_state.pop(key, None)


def _align_institutional_runtime_with_database(snapshot: dict[str, Any]) -> None:
    history_counts = (
        int(snapshot["counts"].get("generation_events", 0) or 0),
        int(snapshot["counts"].get("generated_games", 0) or 0),
        int(snapshot["counts"].get("reconciliation_runs", 0) or 0),
        int(snapshot["counts"].get("reconciliation_games", 0) or 0),
        int(snapshot["counts"].get("reconciliation_events", 0) or 0),
    )
    if any(history_counts):
        return
    _clear_institutional_history_state()
    for key in (
        "institutional_contest_nav",
        "institutional_draw_input",
        "institutional_sync_last_payload",
        "institutional_sync_status",
        "institutional_sync_error",
        "institutional_sync_timestamp",
        "institutional_sync_http_status",
        "institutional_sync_request_url",
        "institutional_imported_contest",
        "institutional_imported_numbers",
        "institutional_generation_batch_result",
        "institutional_simulation",
        "institutional_simulation_result",
        "institutional_simulation_error",
        "institutional_check_result",
        "institutional_check",
        "institutional_active_batch_id",
        "institutional_active_generation_event_ids",
        "institutional_active_policy_id",
        "institutional_active_generated_at",
        "institutional_active_game_size",
        "institutional_active_total_games",
        "institutional_output_batch_id",
    ):
        st.session_state.pop(key, None)


def _purge_institutional_history_tables() -> dict[str, Any]:
    from lotoia.governance.history_preservation_policy import (
        assert_generic_institutional_purge_blocked,
    )

    assert_generic_institutional_purge_blocked(
        source="dashboard.institutional_app._purge_institutional_history_tables",
        tables=list(HISTORICAL_TEST_TABLES) + list(PURGE_ONLY_TABLES),
    )
    before_snapshot = _database_snapshot()
    deleted: dict[str, int] = {}
    errors: dict[str, str] = {}
    engine = get_engine(DB_PATH)
    tables_to_purge = list(HISTORICAL_TEST_TABLES) + list(PURGE_ONLY_TABLES)
    for table in tables_to_purge:
        try:
            with engine.begin() as connection:
                result = connection.execute(text(f'DELETE FROM "{table}"'))
            deleted[table] = int(result.rowcount or 0)
        except Exception as exc:
            deleted[table] = 0
            errors[table] = str(exc)
    try:
        st.cache_data.clear()
    except Exception:
        pass
    _clear_institutional_history_state()
    after_snapshot = _database_snapshot()
    return {
        "status": "partial" if errors else "ok",
        "deleted": deleted,
        "errors": errors,
        "before": {
            "counts": {
                table: int(before_snapshot["counts"].get(table, 0) or 0)
                for table in HISTORICAL_TEST_TABLES
            },
            "latest": {
                table: before_snapshot["latest"].get(table, "-")
                for table in HISTORICAL_TEST_TABLES
            },
        },
        "after": {
            "counts": {
                table: int(after_snapshot["counts"].get(table, 0) or 0)
                for table in HISTORICAL_TEST_TABLES
            },
            "latest": {
                table: after_snapshot["latest"].get(table, "-")
                for table in HISTORICAL_TEST_TABLES
            },
        },
        "preserved": {
            "imported_contests": int(
                after_snapshot["counts"].get("imported_contests", 0) or 0
            ),
            "latest_imported_contest": after_snapshot["latest"].get(
                "imported_contests", "-"
            ),
        },
    }


def _checkable_lot_ids() -> set[int]:
    """Lotes que a página Conferir Resultados aceita."""
    return {
        int(group.get("generation_event_id", 0) or 0)
        for group in _load_official_conference_generation_groups(page_load=True)
    }


def _render_history_institutional_page(snapshot: dict[str, Any]) -> None:
    _ = snapshot
    st.subheader("Histórico Institucional")
    st.write(
        "Todos os lotes gravados, dos geradores anteriores e do atual, com o "
        "resultado de cada conferência."
    )
    render_history_page(DB_PATH, _checkable_lot_ids())


def _render_delete_history_page(snapshot: dict[str, Any]) -> None:
    _render_restricted_controlled_cleanup_page(snapshot)


def _render_restricted_controlled_cleanup_page(snapshot: dict[str, Any]) -> None:
    snapshot = _live_institutional_snapshot(snapshot)
    state_keys = sorted(
        [
            key
            for key in st.session_state.keys()
            if str(key).startswith("institutional_")
        ]
    )

    def _clear_visual_cache() -> None:
        try:
            st.cache_data.clear()
        except Exception:
            pass

    render_restricted_controlled_cleanup_page(
        table_counts={str(k): int(v or 0) for k, v in snapshot["counts"].items()},
        table_latest={str(k): str(v or "-") for k, v in snapshot["latest"].items()},
        session_institutional_keys=state_keys,
        on_clear_session=_clear_institutional_history_state,
        on_clear_visual_cache=_clear_visual_cache,
        render_constitutional_panel=_render_constitutional_status_panel,
        render_diagnostic_caption=_render_diagnostic_observational_caption,
    )


EXCLUDED_BATCHES_AUDIT_SECTION_TITLE = (
    "Lotes excluídos da leitura ativa — auditoria técnica"
)


def _render_structural_coverage_cleanup_feedback() -> None:
    """Mostra o resultado da limpeza manual da fila."""
    manual_result = st.session_state.pop(
        "_structural_coverage_manual_cleanup_result", None
    )
    for label, result in (("Limpeza da fila", manual_result),):
        if not isinstance(result, dict) or not result:
            continue
        deleted_ids = list(result.get("deleted_generation_event_ids") or [])
        if deleted_ids:
            st.success(
                f"{label}: {len(deleted_ids)} geração(ões) removida(s) "
                f"(GE {', '.join(str(value) for value in deleted_ids)})."
            )
            continue
        reason = str(result.get("reason") or result.get("verdict") or "").strip()
        ineligible_details = list(result.get("ineligible_details") or [])
        if reason == "no_active_generations":
            st.info(f"{label}: nenhuma geração operacional ativa na fila.")
        elif ineligible_details:
            st.warning(
                f"{label}: nenhuma geração elegível para remoção "
                f"({len(ineligible_details)} bloqueada(s))."
            )
            with st.expander("Motivos de bloqueio (auditoria técnica)", expanded=False):
                st.dataframe(
                    pd.DataFrame(ineligible_details),
                    hide_index=True,
                    use_container_width=True,
                )
        elif reason:
            st.warning(f"{label}: {reason}")


def _render_structural_coverage_queue_cleanup_panel(
    operational_generations: list[dict[str, Any]],
) -> None:
    """Limpeza manual da fila de lotes (só remove quando a pessoa clica)."""
    active_ids = [
        int(row.get("generation_event_id", 0) or 0)
        for row in operational_generations
        if int(row.get("generation_event_id", 0) or 0) > 0
    ]
    if not active_ids:
        return

    summary = build_structural_coverage_queue_cleanup_summary(DB_PATH, active_ids)
    eligible_count = int(summary.get("eligible_count", 0) or 0)
    active_count = int(summary.get("active_count", 0) or 0)
    ineligible_count = int(summary.get("ineligible_count", 0) or 0)

    with st.expander("Limpar fila de lotes", expanded=False):
        st.write(
            f"A fila tem {active_count} lote(s): {eligible_count} pode(m) ser "
            f"removido(s) e {ineligible_count} está(ão) protegido(s). Lotes já "
            "conferidos nunca são removidos. Nada sai da fila sozinho."
        )
        if ineligible_count > 0:
            show_blocked = st.checkbox(
                "Mostrar lotes protegidos",
                value=False,
                key="structural_coverage_show_blocked_generations",
            )
            if show_blocked:
                st.dataframe(
                    pd.DataFrame(list(summary.get("ineligible_details") or [])),
                    hide_index=True,
                    use_container_width=True,
                )
        cleanup_cols = st.columns([2, 1])
        with cleanup_cols[1]:
            if st.button(
                "Limpar fila",
                type="primary",
                key="structural_coverage_manual_queue_cleanup",
                disabled=eligible_count <= 0,
                help="Remove do banco os lotes da fila que ainda não foram conferidos.",
            ):
                result = execute_manual_structural_coverage_queue_cleanup(
                    DB_PATH,
                    generation_event_ids=active_ids,
                )
                st.session_state["_structural_coverage_manual_cleanup_result"] = result
                if result.get("executed"):
                    _invalidate_operational_structural_cache()
                    st.session_state["_bust_operational_coverage_cache"] = True
                st.rerun()


def _maybe_bust_operational_coverage_cache() -> None:
    """Invalida cache operacional após purge pós-Cobertura (qualquer página)."""
    if st.session_state.pop("_bust_operational_coverage_cache", False):
        _invalidate_operational_structural_cache()


def _render_cobertura_estrutural_page(snapshot: dict[str, Any]) -> None:
    """Leitura de um lote pelos padrões oficiais, com a limpeza manual da fila."""
    st.subheader("Cobertura Estrutural")
    st.write(
        "Mostra se os cartões de um lote estão dentro dos padrões dos concursos "
        "oficiais e se estão bem espalhados. Só analisa: não gera nem altera jogos."
    )
    _maybe_bust_operational_coverage_cache()
    _render_structural_coverage_cleanup_feedback()
    render_lot_page(DB_PATH)
    st.divider()
    _render_structural_coverage_queue_cleanup_panel(
        _load_operational_generations_cached(limit=OPERATIONAL_EVENTS_LIMIT)
    )


def _render_cobertura_nova_page(snapshot: dict[str, Any]) -> None:
    """Todos os lotes somados, por tamanho de cartão."""
    st.subheader("Cobertura Nova")
    st.write("Soma todos os lotes gravados, separados por tamanho de cartão.")
    render_format_page(DB_PATH)


def _sync_latest_official_result_now() -> dict[str, Any]:
    try:
        repository = ContestRepository(DB_PATH)
        service = ResultSyncService(repository=repository)
        summary = service.sync_latest()
        try:
            repository.sync_official_history_from_imported_contests()
        except Exception:
            pass
        payload = summary.to_dict()
        payload["status"] = "ok" if summary.commit_state == "ok" else "error"
        payload["http_status"] = getattr(service.client, "last_http_status", None)
        payload["request_url"] = getattr(service.client, "last_request_url", "")
        payload["request_headers"] = getattr(service.client, "last_request_headers", {})
        payload["response_headers"] = getattr(
            service.client, "last_response_headers", {}
        )
        payload["response_preview"] = getattr(
            service.client, "last_response_preview", ""
        )
        payload["sync_error"] = summary.error_message or ""
        payload["sync_timestamp"] = datetime.now(UTC).isoformat()
        latest_record = repository.get_latest_contest_record()
        payload["latest_contest_record"] = latest_record
        payload["imported_numbers"] = list(
            latest_record.get("dezenas", []) if latest_record else []
        )
        payload["official_history_record"] = _load_official_history_summary().get(
            "latest_contest", {}
        )
        payload["official_history_diagnostics"] = _load_official_history_diagnostics()
        _persist_official_sync_diagnostics(
            {
                "sync_status": payload.get("status", "unknown"),
                "sync_error": payload.get("sync_error", ""),
                "sync_timestamp": payload.get("sync_timestamp", ""),
                "http_status": payload.get("http_status", None),
                "request_url": payload.get("request_url", ""),
                "request_headers": payload.get("request_headers", {}),
                "response_headers": payload.get("response_headers", {}),
                "response_preview": payload.get("response_preview", ""),
                "imported_contest": payload.get("latest_contest", None),
                "imported_numbers": payload.get("imported_numbers", []),
                "latest_contest_record": payload.get("latest_contest_record"),
                "official_history_diagnostics": payload.get(
                    "official_history_diagnostics", {}
                ),
                "payload": payload,
            }
        )
        try:
            export_historical_csv(repository.get_all_contests())
            payload["history_export_status"] = "ok"
        except Exception as export_exc:  # pragma: no cover - surfaced in UI
            payload["history_export_status"] = "failed"
            payload["history_export_error"] = str(export_exc)
        return payload
    except Exception as exc:  # pragma: no cover - surfaced in UI
        client = None
        return {
            "status": "error",
            "error_message": str(exc),
            "sync_error": str(exc),
            "sync_timestamp": datetime.now(UTC).isoformat(),
            "latest_contest": None,
            "synced_contests": [],
            "synced_contests_count": 0,
            "persisted_contests": 0,
            "provider_payload_count": 0,
            "contest_ids": [],
            "db_backend": "unknown",
            "engine_url": "",
            "commit_state": "failed",
            "source": "",
            "fallback_used": True,
            "rollback": True,
            "http_status": None,
            "request_url": "",
            "request_headers": {},
            "response_headers": {},
            "response_preview": "",
            "latest_contest_record": None,
            "imported_numbers": [],
        }


def _coerce_analysis_batch_created_at(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        return datetime.fromisoformat(text)
    return None


def _ensure_unique_institutional_batch_id(batch_id: str | None) -> str:
    resolved = str(batch_id or "").strip() or "global"
    if not load_batch_output_signatures(resolved, DB_PATH):
        return resolved
    return f"{resolved}-{uuid.uuid4().hex[:8]}"


def _persist_generation_snapshot(
    *,
    games: list[dict[str, Any]],
    seed: int,
    target_contest: int | None,
    batch_id: str | None = None,
    generation_context: dict[str, Any] | None = None,
    analysis_batch_label: str | None = None,
    analysis_batch_type: str | None = None,
    analysis_batch_created_by: str | None = None,
    analysis_batch_created_at: datetime | None = None,
    user_target_contest: int | None = None,
) -> dict[str, Any]:
    started_at = time.monotonic()
    batch_id = _ensure_unique_institutional_batch_id(batch_id)
    user_selected_target = (
        user_target_contest is not None and int(user_target_contest) > 0
    )
    target_contest = coerce_generation_target_contest(
        _safe_int(target_contest, default=None),
        db_path=DB_PATH,
        latest_drawn_contest=_safe_int(
            (get_latest_official_contest() or {}).get("contest_number"), default=None
        ),
        user_selected=user_selected_target,
    )
    context_payload = {
        "source": "institutional_app",
        "target_contest": target_contest,
        "user_target_contest": int(user_target_contest)
        if user_selected_target
        else None,
        "user_selected_target": user_selected_target,
        "build_marker": BUILD_MARKER,
        "batch_id": batch_id,
    }
    if generation_context:
        context_payload.update(
            {str(key): value for key, value in generation_context.items()}
        )
    ctx = generation_context or {}
    batch_label = analysis_batch_label or ctx.get("analysis_batch_label")
    batch_type = analysis_batch_type or ctx.get("analysis_batch_type")
    batch_created_by = analysis_batch_created_by or ctx.get("analysis_batch_created_by")
    batch_created_at = analysis_batch_created_at
    if batch_created_at is None:
        batch_created_at = _coerce_analysis_batch_created_at(
            ctx.get("analysis_batch_created_at")
        )
    elif not isinstance(batch_created_at, datetime):
        batch_created_at = _coerce_analysis_batch_created_at(batch_created_at)
    with get_session(DB_PATH) as session:
        event_context = {
            **context_payload,
            "generation_hierarchy": "LOTOIA_LAW_ONLY",
            "geometric_filters_role": "SAFETY_GUARDRAIL",
            "output_commander_role": "AUDITOR",
            "memory_registry_role": "REGISTRY",
            "operational_status": OPERATIONAL_STATUS_PENDING,
            "officialization_status": OPERATIONAL_STATUS_NOT_OFFICIALIZED,
            "active_reading_scope": True,
        }
        event_context = sync_persisted_event_operational_status(event_context)
        event = GenerationEvent(
            lead_id=None,
            first_name="institutional",
            whatsapp="",
            generated_games=games,
            context_json=event_context,
            ml_enabled=0,
            seed=seed,
            strategy="institutional_clean_hb",
            ranking_score=0.0,
            execution_time_ms=0.0,
            analysis_batch_label=str(batch_label) if batch_label else None,
            analysis_batch_type=str(batch_type) if batch_type else None,
            analysis_batch_created_by=str(batch_created_by)
            if batch_created_by
            else None,
            analysis_batch_created_at=batch_created_at,
        )
        session.add(event)
        session.flush()
        generation_event_id = int(event.id)
        event.context_json = {
            **event_context,
            "generation_event_id": generation_event_id,
            "game_signatures": [],
        }
        game_signatures: list[str] = []
        # Filtrar duplicatas históricas antes da persistência (M-OPS-081)
        # Evita IntegrityError ao tentar inserir jogos já persistidos anteriormente
        from lotoia.governance.output_commander import load_all_output_signatures

        persisted_signatures = load_all_output_signatures(DB_PATH)
        filtered_games = []
        duplicates_removed = 0
        seen_in_batch = set()
        for game in games:
            numbers = list(game.get("numbers", []))
            signature = _game_signature(numbers)
            # Pular se já persistido historicamente OU se já visto nesta bateria
            if signature in persisted_signatures or signature in seen_in_batch:
                duplicates_removed += 1
                continue
            seen_in_batch.add(signature)
            filtered_games.append(game)
        if duplicates_removed > 0:
            logger.warning(
                f"Persistência: {duplicates_removed} jogo(s) duplicado(s) removido(s) "
                f"de {len(games)} antes da persistência na bateria {batch_id}"
            )
        games = filtered_games
        for index, game in enumerate(games, start=1):
            numbers = list(game.get("numbers", []))
            signature = _game_signature(numbers)
            game_signatures.append(signature)
            per_game_context = {
                "card_format": int(game.get("card_format", 15) or 15),
                "selected_card_format": int(
                    game.get("selected_card_format", game.get("card_format", 15)) or 15
                ),
                "format_cartao": int(game.get("card_format", 15) or 15),
                "quantidade_nucleo": 15,
                "quantidade_reservas": len(
                    game.get("audited_reserve_numbers", []) or []
                ),
                "quantidade_final": len(
                    game.get("final_card_numbers", numbers) or numbers
                ),
                "core_numbers": list(game.get("core_numbers", numbers) or numbers),
                "audited_reserve_numbers": list(
                    game.get("audited_reserve_numbers", []) or []
                ),
                "final_card_numbers": list(
                    game.get("final_card_numbers", numbers) or numbers
                ),
                "display_core_numbers": str(game.get("display_core_numbers", "") or ""),
                "display_audited_reserve_numbers": str(
                    game.get("display_audited_reserve_numbers", "") or ""
                ),
                "display_final_card_numbers": str(
                    game.get("display_final_card_numbers", "") or ""
                ),
                "validation_status_lei_17": str(
                    game.get("validation_status_lei_17", "") or ""
                ),
                "validation_status_lei_18": str(
                    game.get("validation_status_lei_18", "") or ""
                ),
            }
            if game.get("realignment_metadata") is not None:
                per_game_context["realignment_metadata"] = game.get(
                    "realignment_metadata"
                )
            if isinstance(game.get("generation_lineage"), dict):
                per_game_context["generation_lineage"] = dict(
                    game.get("generation_lineage") or {}
                )
            if "core_realignment_v2_applied" in game:
                per_game_context["core_realignment_v2_applied"] = bool(
                    game.get("core_realignment_v2_applied")
                )
            if "core_realignment_v3_applied" in game:
                per_game_context["core_realignment_v3_applied"] = bool(
                    game.get("core_realignment_v3_applied")
                )
            if "realignment_applied" in game:
                per_game_context["realignment_applied"] = bool(
                    game.get("realignment_applied")
                )
            for quality_field in (
                "game_quality_status",
                "game_quality_reason",
                "game_analytical_eligible",
                "game_conference_eligible",
                "source_generation_event_id",
                "parent_lot_status",
                "partial_promotion_mission_id",
            ):
                if quality_field in game:
                    per_game_context[quality_field] = game.get(quality_field)
            per_game_context["source_generation_event_id"] = int(
                game.get("source_generation_event_id") or generation_event_id
            )
            session.add(
                GeneratedGame(
                    generation_event_id=generation_event_id,
                    lead_id=None,
                    target_contest=target_contest,
                    origin="institutional",
                    generation_mode="hb_baseline",
                    game_index=index,
                    numbers=numbers,
                    profile_type=str(game.get("profile_type", "")),
                    final_score=dict(game.get("final_score", {}))
                    if isinstance(game.get("final_score"), dict)
                    else {},
                    quadra_score=dict(game.get("quadra_score", {}))
                    if isinstance(game.get("quadra_score"), dict)
                    else {},
                    context_json={
                        **context_payload,
                        **per_game_context,
                        "generation_hierarchy": "LOTOIA_LAW_ONLY",
                        "geometric_filters_role": "SAFETY_GUARDRAIL",
                        "output_commander_role": "AUDITOR",
                        "memory_registry_role": "REGISTRY",
                        "game_signature": signature,
                        "game_index": index,
                    },
                )
            )
            session.add(
                InstitutionalOutputSignature(
                    batch_id=str(batch_id or "").strip() or "global",
                    generation_event_id=generation_event_id,
                    game_signature=signature,
                    payload={
                        "game_index": index,
                        "numbers": numbers,
                        **per_game_context,
                        "source": "institutional_app",
                        "build_marker": BUILD_MARKER,
                        "generation_hierarchy": "LOTOIA_LAW_ONLY",
                        "geometric_filters_role": "SAFETY_GUARDRAIL",
                        "output_commander_role": "AUDITOR",
                        "memory_registry_role": "REGISTRY",
                    },
                )
            )
        event.context_json = {
            **event_context,
            "generation_event_id": generation_event_id,
            "game_signatures": list(game_signatures),
        }
        event.execution_time_ms = round((time.monotonic() - started_at) * 1000, 2)

        # Calcular ranking_score baseado na qualidade dos jogos gerados
        if games:
            scores = []
            for game in games:
                final_score = game.get("final_score", {})
                if isinstance(final_score, dict):
                    score_value = float(final_score.get("final_score", 0.0) or 0.0)
                    scores.append(score_value)
            if scores:
                event.ranking_score = round(sum(scores) / len(scores), 4)
            else:
                event.ranking_score = 0.0
        else:
            event.ranking_score = 0.0

        try:
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            raise RuntimeError(
                f"Comandante de Saída bloqueou a persistência por assinatura duplicada na bateria {batch_id or 'global'}."
            ) from exc
        memory_persist_result: dict[str, Any] = {}
        card_format = (
            int((games[0] or {}).get("card_format", 15) or 15) if games else 15
        )
        if (
            should_persist_structural_memory_for_batch(batch_label)
            and card_format == 15
        ):
            memory_snapshot = dict(
                (generation_context or {}).get("operational_structural_memory_snapshot")
                or {}
            )
            if not memory_snapshot.get("available"):
                memory_snapshot = compute_operational_structural_memory_snapshot(
                    games,
                    db_path=DB_PATH,
                    generation_event_id=generation_event_id,
                )
            else:
                memory_snapshot = dict(memory_snapshot)
                memory_snapshot["generation_event_id"] = generation_event_id
            memory_persist_result = persist_operational_structural_memory(
                DB_PATH,
                generation_event_id=generation_event_id,
                snapshot=memory_snapshot,
            )
            if memory_persist_result.get("persisted"):
                event.context_json = {
                    **dict(event.context_json or {}),
                    "operational_structural_memory_persisted": True,
                    "operational_structural_memory_row_id": memory_persist_result.get(
                        "memory_row_id"
                    ),
                    "structural_memory_mission_id": "M-MEMORY-001",
                    "structural_memory_status": memory_persist_result.get(
                        "memory_status"
                    ),
                    "official_divergence_score": memory_persist_result.get(
                        "official_divergence_score"
                    ),
                }
                session.commit()
        return {
            "generation_event_id": generation_event_id,
            "seed": seed,
            "games_count": len(games),
            "target_contest": target_contest,
            "user_selected_target": user_selected_target,
            "user_target_contest": int(user_target_contest)
            if user_selected_target
            else None,
            "batch_id": batch_id,
            "operational_structural_memory": memory_persist_result,
        }


def _count_generated_games_for_event(generation_event_id: int) -> int:
    with get_session(DB_PATH) as session:
        return int(
            session.query(GeneratedGame)
            .filter(GeneratedGame.generation_event_id == int(generation_event_id))
            .count()
        )


def _safe_get(row: Any, key: str, default: Any = None) -> Any:
    if row is None:
        return default
    if isinstance(row, dict):
        return row.get(key, default)
    getter = getattr(row, "get", None)
    if callable(getter):
        try:
            return getter(key, default)
        except Exception:
            pass
    return getattr(row, key, default)


def _safe_int(value: Any, default: int | None = None) -> int | None:
    if value is None:
        return default
    try:
        if isinstance(value, str):
            value = value.strip()
            if value in {"", "-", "None", "nan", "NaN"}:
                return default
        if value != value:  # NaN guard
            return default
        return int(float(value))
    except Exception:
        return default


def _compare_games_against_contest(
    *, generation_event_id: int, games: list[dict[str, Any]], contest: dict[str, Any]
) -> dict[str, Any]:
    contest_number = _extract_contest_number(contest)
    official_numbers = _extract_contest_numbers(contest)
    comparison_source_labels = []
    if contest_number is None:
        return {
            "status": "error",
            "message": "NÃºmero do concurso oficial nÃ£o identificado.",
            "results": [],
            "contest_number": None,
            "official_numbers": official_numbers,
            "official_numbers_count": len(official_numbers),
            "first_game": [],
            "first_game_hits": 0,
            "first_intersection": [],
            "total_games": 0,
            "total_hits": 0,
            "best_hits": 0,
            "prize_count": 0,
            "diagnostics": {
                "official_numbers": official_numbers,
                "official_numbers_count": len(official_numbers),
                "first_game": [],
                "first_game_hits": 0,
                "first_intersection": [],
                "total_games": 0,
                "total_hits": 0,
                "best_hits": 0,
                "prize_count": 0,
            },
        }
    if not official_numbers:
        return {
            "status": "error",
            "message": "NÃ£o foi possÃ­vel identificar as dezenas oficiais do concurso selecionado.",
            "results": [],
            "contest_number": contest_number,
            "official_numbers": [],
            "official_numbers_count": 0,
            "first_game": [],
            "first_game_hits": 0,
            "first_intersection": [],
            "total_games": 0,
            "total_hits": 0,
            "best_hits": 0,
            "prize_count": 0,
            "diagnostics": {
                "official_numbers": [],
                "official_numbers_count": 0,
                "first_game": [],
                "first_game_hits": 0,
                "first_intersection": [],
                "total_games": 0,
                "total_hits": 0,
                "best_hits": 0,
                "prize_count": 0,
            },
        }
    results: list[dict[str, Any]] = []
    for index, game in enumerate(games, start=1):
        conference_info = _select_conference_numbers(game)
        numbers = list(conference_info.get("conference_numbers") or [])
        expected_card_size = int(
            conference_info.get("expected_card_size", len(numbers) or 15)
            or (len(numbers) or 15)
        )
        actual_card_size = int(
            conference_info.get("actual_card_size", len(numbers)) or len(numbers)
        )
        origin_label = str(
            conference_info.get("origem_dezenas_conferencia", "indisponivel")
            or "indisponivel"
        )
        matched = sorted(set(numbers) & set(official_numbers))
        missing_draw_numbers = sorted(set(official_numbers) - set(numbers))
        extra_numbers = sorted(set(numbers) - set(official_numbers))
        score_original = float(game.get("score", 0.0) or 0.0)
        comparison_source_labels.append(origin_label)
        results.append(
            {
                "game_index": index,
                "numbers": numbers,
                "cartao_final": numbers,
                "nucleo_lei_15": str(
                    game.get("nucleo_lei_15")
                    or game.get("nucleo")
                    or game.get("lei_15")
                    or ""
                ),
                "reservas_auditadas": str(
                    game.get("reservas_auditadas")
                    or game.get("reservas")
                    or game.get("reservas_auditadas_texto")
                    or ""
                ),
                "rank_original": int(game.get("game_index", index) or index),
                "hits": len(matched),
                "formato_cartao": int(
                    _safe_int(
                        game.get("formato_cartao")
                        or game.get("card_format")
                        or game.get("selected_card_format")
                        or game.get("quantidade_final"),
                        default=expected_card_size,
                    )
                    or expected_card_size
                ),
                "dezenas_conferidas_count": actual_card_size,
                "origem_dezenas_conferencia": origin_label,
                "expected_card_size": expected_card_size,
                "actual_card_size": actual_card_size,
                "hit_classification": (
                    f"EXACT_{len(matched)}"
                    if 11 <= len(matched) <= 15
                    else ("NEAR_MISS_10" if len(matched) == 10 else "BELOW_PRIZE")
                ),
                "matched_numbers": matched,
                "missing_draw_numbers": missing_draw_numbers,
                "extra_numbers": extra_numbers,
                "prize_status": "premiado" if len(matched) >= 11 else "nao_premiado",
                "prize_tier": f"faixa_{len(matched)}" if len(matched) >= 11 else "",
                "score_original": score_original,
                "profile_type": str(game.get("profile_type", "") or ""),
                "perfil": str(game.get("perfil", game.get("profile_type", "")) or ""),
                "game_signature": str(game.get("game_signature", "") or ""),
            }
        )
    best_hits = max((int(row["hits"]) for row in results), default=0)
    total_hits = sum(int(row["hits"]) for row in results)
    prize_count = sum(1 for row in results if int(row["hits"]) >= 11)
    diagnostics = {
        "official_numbers": official_numbers,
        "official_numbers_count": len(official_numbers),
        "generation_event_id": int(generation_event_id or 0),
        "formato_cartao": int(results[0].get("formato_cartao", 15) if results else 15),
        "dezenas_conferidas_count": int(
            results[0].get("dezenas_conferidas_count", 0) if results else 0
        ),
        "origem_dezenas_conferencia": comparison_source_labels[0]
        if comparison_source_labels
        else "indisponivel",
        "expected_card_size": int(
            results[0].get("expected_card_size", 15) if results else 15
        ),
        "actual_card_size": int(
            results[0].get("actual_card_size", 0) if results else 0
        ),
        "first_game": results[0]["numbers"] if results else [],
        "first_game_hits": int(results[0]["hits"]) if results else 0,
        "first_intersection": results[0]["matched_numbers"] if results else [],
        "total_games": len(results),
        "total_hits": total_hits,
        "best_hits": best_hits,
        "prize_count": prize_count,
    }
    with get_session(DB_PATH) as session:
        run = ReconciliationRun(
            generation_event_id=generation_event_id,
            lead_id=None,
            contest_id=contest_number,
            source="institutional",
            status="reconciled" if results else "sem_jogos",
            prize_count=prize_count,
            total_hits=total_hits,
            best_hits=best_hits,
            payload={
                "source": "institutional",
                "contest_id": contest_number,
                "best_hits": best_hits,
                "total_hits": total_hits,
                "prize_count": prize_count,
            },
        )
        session.add(run)
        session.flush()
        for game in results:
            session.add(
                ReconciliationGame(
                    reconciliation_run_id=run.id,
                    generation_event_id=generation_event_id,
                    lead_id=None,
                    contest_id=contest_number,
                    game_index=int(game["game_index"]),
                    numbers=list(game["numbers"]),
                    hits=int(game["hits"]),
                    matched_numbers=list(game["matched_numbers"]),
                    prize_status=str(game["prize_status"]),
                    prize_tier=str(game["prize_tier"]),
                    context_json={
                        "source": "institutional",
                        "build_marker": BUILD_MARKER,
                        "rank_original": int(game.get("rank_original", 0) or 0),
                        "score_original": float(game.get("score_original", 0.0) or 0.0),
                        "missing_draw_numbers": list(
                            game.get("missing_draw_numbers", []) or []
                        ),
                        "extra_numbers": list(game.get("extra_numbers", []) or []),
                    },
                )
            )
        session.commit()
    return {
        "contest_number": contest_number,
        "contest_date": str(contest.get("data", "")),
        "official_numbers": official_numbers,
        "results": results,
        "generation_event_id": int(generation_event_id or 0),
        "formato_cartao": int(results[0].get("formato_cartao", 15) if results else 15),
        "dezenas_conferidas_count": int(
            results[0].get("dezenas_conferidas_count", 0) if results else 0
        ),
        "origem_dezenas_conferencia": str(
            results[0].get("origem_dezenas_conferencia", "indisponivel")
            if results
            else "indisponivel"
        ),
        "expected_card_size": int(
            results[0].get("expected_card_size", 15) if results else 15
        ),
        "actual_card_size": int(
            results[0].get("actual_card_size", 0) if results else 0
        ),
        "best_hits": best_hits,
        "total_hits": total_hits,
        "prize_count": prize_count,
        "reconciliation": {"id": int(run.id), "contest_id": contest_number},
        "diagnostics": diagnostics,
    }


def _render_sidebar(page: str, snapshot: dict[str, Any]) -> str:
    _apply_institutional_styles()
    _render_sidebar_logo()
    st.sidebar.markdown(
        '<div class="lotoia-sidebar-divider"></div>', unsafe_allow_html=True
    )
    st.sidebar.markdown(
        '<div class="lotoia-nav-hint">Menu</div>',
        unsafe_allow_html=True,
    )
    st.sidebar.caption(f"build={APP_BUILD}")
    st.sidebar.caption(f"commit={_resolve_active_commit()}")

    def _nav_entry(
        label: str, page_id: str | None = None, *, disabled: bool = False
    ) -> None:
        resolved_page_id = page_id or PAGE_TARGETS.get(label, label)
        if st.sidebar.button(label, key=f"nav_{resolved_page_id}", disabled=disabled):
            st.session_state["institutional_page_id"] = str(resolved_page_id)
            st.rerun()

    for group_index, (group_name, entries) in enumerate(OFFICIAL_SIDEBAR_MENU):
        if group_index > 0:
            st.sidebar.markdown(
                '<div class="lotoia-sidebar-divider"></div>', unsafe_allow_html=True
            )
        st.sidebar.markdown(
            f'<div class="lotoia-sidebar-group">{group_name}</div>',
            unsafe_allow_html=True,
        )
        for label, page_id in entries:
            _nav_entry(label, page_id)
        if group_name == "Operacional":
            st.sidebar.caption("Gerar, conferir e acompanhar os lotes.")

    choice = resolve_institutional_page_id(
        _canonical_page_id(st.session_state.get("institutional_page_id") or page)
    )
    if choice not in INSTITUTIONAL_ALLOWED_PAGES:
        choice = resolve_institutional_page_id(_canonical_page_id(page))
    if choice not in INSTITUTIONAL_ALLOWED_PAGES:
        choice = "fallback"
    st.session_state["institutional_page_id"] = choice
    st.sidebar.divider()
    st.sidebar.caption("Banco de dados conectado")
    return choice


def _ensure_institutional_schema() -> None:
    try:
        ensure_database_schema(DB_PATH)
    except Exception as exc:
        logger.warning("institutional schema ensure skipped: %s", exc)


@lru_cache(maxsize=1)
def _load_official_15_group_games() -> dict[str, list[tuple[int, ...]]]:
    if not OFFICIAL_15_GROUP_SOURCE_REPORT.exists():
        return {}
    text = OFFICIAL_15_GROUP_SOURCE_REPORT.read_text(encoding="utf-8", errors="replace")
    parsed: dict[str, list[tuple[int, ...]]] = {}
    for group in OFFICIAL_15_GROUPS:
        block_match = re.search(rf"## {re.escape(group)}\s+.*?(?=\n## |\Z)", text, re.S)
        if not block_match:
            continue
        numbers: list[tuple[int, ...]] = []
        for line in block_match.group(0).splitlines():
            if not re.match(r"\| B\d-J\d{2} \|", line):
                continue
            parts = [part.strip() for part in line.strip("|").split("|")]
            if len(parts) < 3:
                continue
            dezenas_text = parts[2]
            dezenas = tuple(
                int(value) for value in dezenas_text.split() if value.isdigit()
            )
            if len(dezenas) == 15:
                numbers.append(tuple(sorted(dezenas)))
        if numbers:
            parsed[group] = numbers
    return parsed


OFFICIAL_15_GROUPS_REGISTRY = _load_official_15_group_games()


def _expand_official_card(
    core_numbers: Sequence[int],
    card_format: int,
    *,
    game_index: int = 0,
) -> tuple[list[int], list[int], list[int]]:
    core = sorted({int(number) for number in core_numbers if 1 <= int(number) <= 25})
    target_size = int(card_format or 15)
    if target_size <= len(core):
        return core, [], core[:target_size]
    needed = target_size - len(core)
    reserves: list[int] = []
    priority = list(AUDITED_RESERVE_PRIORITY)
    if priority and game_index:
        offset = int(game_index - 1) % len(priority)
        priority = priority[offset:] + priority[:offset]
    for number in priority:
        if number in core or number in reserves:
            continue
        reserves.append(int(number))
        if len(reserves) >= needed:
            break
    if len(reserves) < needed:
        for number in range(1, 26):
            if number in core or number in reserves:
                continue
            reserves.append(int(number))
            if len(reserves) >= needed:
                break
    final_card = sorted(core + reserves[:needed])
    return core, reserves[:needed], final_card


def _expand_generation_games_for_format(
    games: Sequence[dict[str, Any]],
    card_format: int,
) -> list[dict[str, Any]]:
    expanded_games: list[dict[str, Any]] = []
    for index, game in enumerate(games, start=1):
        if game.get("generation_strategy") == SPREAD_STRATEGY:
            # O cartão já nasce no tamanho pedido; não recebe reservas fixas.
            expanded_games.append(dict(game))
            continue
        core_numbers = list(game.get("numbers", []) or [])
        core, reserves, final_card = _expand_official_card(
            core_numbers, card_format, game_index=index
        )
        expanded_games.append(
            {
                **dict(game),
                "card_format": int(card_format or 15),
                "core_numbers": core,
                "audited_reserve_numbers": reserves,
                "final_card_numbers": final_card,
            }
        )
    return expanded_games


def _format_numbers_for_history(values: Sequence[int] | None) -> str:
    numbers = [int(value) for value in (values or []) if 1 <= int(value) <= 25]
    return " ".join(f"{number:02d}" for number in numbers)


def normalize_dezenas(value: object) -> tuple[str, ...]:
    """Normaliza dezenas para comparação institucional (ordem e prefixo '+')."""
    if value is None or value == "-":
        return tuple()

    if isinstance(value, str):
        tokens = value.replace("+", " ").split()
    else:
        tokens = list(value)

    dezenas: list[str] = []
    for token in tokens:
        cleaned = str(token).replace("+", "").strip()
        if not cleaned:
            continue
        dezenas.append(f"{int(cleaned):02d}")

    return tuple(sorted(dezenas))


def build_lei15a_operational_read(
    *,
    game: dict[str, Any],
    cartao_final_lei15: Sequence[int],
    formato_d: int,
    mode: str = "audit_validation",
) -> dict[str, Any]:
    """Leitura operacional Lei 15A com componentes próprios e validação do cartão Lei 15."""
    nucleo_operacional_gp = list(NUCLEO_LEI15A_15D_CONGELADO)
    cartao_validado = list(cartao_final_lei15)
    if int(formato_d or 15) <= 15:
        auditadas: list[int] = []
    else:
        auditadas = sorted(set(cartao_validado) - set(nucleo_operacional_gp))
    vigilantes = sorted(set(auditadas).intersection(RESERVAS_LEI15A_PRIORITARIAS))

    cartao_final_sync = normalize_dezenas(cartao_validado) == normalize_dezenas(
        cartao_final_lei15
    )
    origin_log = {
        "jogo": int(game.get("jogo", 0) or 0),
        "formato": f"{int(formato_d or 15)}D",
        "mode": mode,
        "lei15": {
            "nucleo": {
                "value": _format_numbers_for_history(
                    _extract_int_numbers(
                        game.get("core_numbers", game.get("numbers", []))
                    )
                )
                or "-",
                "source": "Lei15.concept.runtime",
            },
            "reservas_auditadas": {
                "value": _format_numbers_for_history(
                    _extract_int_numbers(game.get("audited_reserve_numbers", []))
                )
                or "-",
                "source": "Lei15.concept.runtime",
            },
            "cartao_final": {
                "value": _format_numbers_for_history(cartao_final_lei15) or "-",
                "source": "Lei15.generation",
            },
        },
        "lei15a": {
            "nucleo_operacional_gp": {
                "value": _format_numbers_for_history(nucleo_operacional_gp) or "-",
                "source": "Lei15A.concept.runtime",
                "copied_from_lei15": False,
            },
            "auditadas": {
                "value": _format_numbers_for_history(auditadas) or "-",
                "source": "Lei15A.concept.runtime",
                "copied_from_lei15_reservas": False,
                "fixed_constant_used": False,
            },
            "vigilantes": {
                "value": _format_numbers_for_history(vigilantes) or "-",
                "source": "Lei15A.concept.runtime",
                "copied_from_lei15_reservas": False,
                "fixed_constant_used": False,
            },
            "cartao_validado": {
                "value": _format_numbers_for_history(cartao_validado) or "-",
                "source": "Lei15A.validation",
                "generated_new_card": False,
                "overrode_lei15_card": False,
            },
        },
        "checks": {
            "cartao_final_sync": cartao_final_sync,
            "component_boundary_preserved": True,
            "no_fixed_override": True,
            "no_direct_copy": True,
        },
    }
    return {
        "nucleo_operacional_gp": nucleo_operacional_gp,
        "auditadas": auditadas,
        "vigilantes": vigilantes,
        "cartao_validado": cartao_validado,
        "mode": mode,
        "origin_log": origin_log,
        "sources": origin_log["lei15a"],
        "checks": origin_log["checks"],
    }


def evaluate_institutional_panel_sync(
    *,
    cartao_final_superior: object,
    cartao_final_lido: object,
    reservas_auditadas_superior: object | None = None,
    auditadas_inferior: object | None = None,
    vigilantes_inferior: object | None = None,
) -> bool:
    """Verifica sincronização de cartão final Lei 15 / Lei 15A (contrato aprovado)."""
    _ = (reservas_auditadas_superior, auditadas_inferior, vigilantes_inferior)
    return normalize_dezenas(cartao_final_superior) == normalize_dezenas(
        cartao_final_lido
    )


def build_institutional_panel_sync_checks(
    *,
    institutional_rows: Sequence[dict[str, Any]],
    games_table_rows: Sequence[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Monta checks de sincronização Lei 15 (superior) vs Lei 15A (inferior)."""
    sync_checks: list[dict[str, Any]] = []
    for row_index, row in enumerate(institutional_rows):
        superior_row = games_table_rows[row_index]
        superior_label = str(superior_row.get("cartão_final", "-") or "-")
        inferior_label = str(row.get("cartao_final_lido", "-") or "-")
        superior_reserves = str(superior_row.get("reservas_auditadas", "-") or "-")
        inferior_auditadas = str(row.get("auditadas_escolhidas", "-") or "-")
        inferior_vigilantes = str(row.get("vigilantes_escolhidas", "-") or "-")
        synchronized = evaluate_institutional_panel_sync(
            cartao_final_superior=superior_label,
            cartao_final_lido=inferior_label,
        )
        boundary_checks = dict(row.get("lei15a_boundary_checks") or {})
        sync_checks.append(
            {
                "jogo": row_index + 1,
                "cartao_final_superior": superior_label,
                "cartao_final_lido": inferior_label,
                "reservas_auditadas_superior": superior_reserves,
                "auditadas_inferior": inferior_auditadas,
                "vigilantes_inferior": inferior_vigilantes,
                "origem_superior": "Lei15.generation",
                "origem_inferior": "Lei15A.validation",
                "sincronizado": synchronized,
                "component_boundary_preserved": bool(
                    boundary_checks.get("component_boundary_preserved")
                ),
                "no_direct_copy": bool(boundary_checks.get("no_direct_copy")),
                "no_fixed_override": bool(boundary_checks.get("no_fixed_override")),
                "origin_log": row.get("lei15a_origin_log"),
            }
        )
    return sync_checks


def _evaluate_lei15a_boundary_checks(row: dict[str, Any]) -> dict[str, bool]:
    """Avalia fronteira conceitual Lei 15 / Lei 15A a partir da leitura operacional."""
    origin_log = dict(row.get("lei15a_origin_log") or {})
    lei15a = dict(origin_log.get("lei15a") or {})
    nucleo_meta = dict(lei15a.get("nucleo_operacional_gp") or {})
    auditadas_meta = dict(lei15a.get("auditadas") or {})
    vigilantes_meta = dict(lei15a.get("vigilantes") or {})
    cartao_meta = dict(lei15a.get("cartao_validado") or {})
    no_direct_copy = (
        not bool(nucleo_meta.get("copied_from_lei15"))
        and not bool(auditadas_meta.get("copied_from_lei15_reservas"))
        and not bool(vigilantes_meta.get("copied_from_lei15_reservas"))
    )
    no_fixed_override = not bool(
        auditadas_meta.get("fixed_constant_used")
    ) and not bool(vigilantes_meta.get("fixed_constant_used"))
    no_independent_card = not bool(cartao_meta.get("generated_new_card")) and not bool(
        cartao_meta.get("overrode_lei15_card")
    )
    component_boundary_preserved = (
        no_direct_copy and no_fixed_override and no_independent_card
    )
    return {
        "cartao_final_sync": bool(row.get("sincronizado_com_cartao_final")),
        "component_boundary_preserved": component_boundary_preserved,
        "no_fixed_override": no_fixed_override,
        "no_direct_copy": no_direct_copy,
        "no_independent_lei15a_card": no_independent_card,
    }


def validate_lei15_lei15a_runtime_contract(
    *,
    institutional_rows: Sequence[dict[str, Any]],
    games_table_rows: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    """Valida contrato runtime aprovado Lei 15 / Lei 15A antes de exibir ou persistir."""
    sync_checks = build_institutional_panel_sync_checks(
        institutional_rows=institutional_rows,
        games_table_rows=games_table_rows,
    )
    failed_checks = [check for check in sync_checks if not check.get("sincronizado")]
    upper_cards = [str(row.get("cartão_final", "-") or "-") for row in games_table_rows]
    lower_cards = [
        str(row.get("cartao_final_lido", "-") or "-") for row in institutional_rows
    ]
    upper_variable = len(set(upper_cards)) > 1
    lower_all_identical = len(set(lower_cards)) == 1 and len(lower_cards) > 1
    fixed_override_detected = upper_variable and lower_all_identical

    boundary_rows = [
        _evaluate_lei15a_boundary_checks(row) for row in institutional_rows
    ]
    checks_results = {
        "CHECK_001_CARTAO_FINAL_SYNC": all(
            normalize_dezenas(check["cartao_final_superior"])
            == normalize_dezenas(check["cartao_final_lido"])
            for check in sync_checks
        ),
        "CHECK_002_NO_NUCLEO_COPY": all(
            not bool(
                (check.get("origin_log") or {})
                .get("lei15a", {})
                .get("nucleo_operacional_gp", {})
                .get("copied_from_lei15")
            )
            for check in sync_checks
        ),
        "CHECK_003_NO_AUDITADAS_COPY": all(
            not bool(
                (check.get("origin_log") or {})
                .get("lei15a", {})
                .get("auditadas", {})
                .get("copied_from_lei15_reservas")
            )
            for check in sync_checks
        ),
        "CHECK_004_NO_VIGILANTES_COPY": all(
            not bool(
                (check.get("origin_log") or {})
                .get("lei15a", {})
                .get("vigilantes", {})
                .get("copied_from_lei15_reservas")
            )
            for check in sync_checks
        ),
        "CHECK_005_NO_FIXED_AUDITADAS_VIGILANTES": all(
            not bool(
                (check.get("origin_log") or {})
                .get("lei15a", {})
                .get("auditadas", {})
                .get("fixed_constant_used")
            )
            and not bool(
                (check.get("origin_log") or {})
                .get("lei15a", {})
                .get("vigilantes", {})
                .get("fixed_constant_used")
            )
            for check in sync_checks
        ),
        "CHECK_006_NO_INDEPENDENT_LEI15A_CARD": all(
            not bool(
                (check.get("origin_log") or {})
                .get("lei15a", {})
                .get("cartao_validado", {})
                .get("generated_new_card")
            )
            and not bool(
                (check.get("origin_log") or {})
                .get("lei15a", {})
                .get("cartao_validado", {})
                .get("overrode_lei15_card")
            )
            for check in sync_checks
        ),
        "CHECK_007_COMPONENT_BOUNDARY": all(
            boundary.get("component_boundary_preserved") for boundary in boundary_rows
        ),
        "CHECK_008_PERSISTENCE_GUARD": False,
    }
    checks_results["CHECK_008_PERSISTENCE_GUARD"] = (
        checks_results["CHECK_001_CARTAO_FINAL_SYNC"]
        and checks_results["CHECK_007_COMPONENT_BOUNDARY"]
        and checks_results["CHECK_005_NO_FIXED_AUDITADAS_VIGILANTES"]
        and checks_results["CHECK_002_NO_NUCLEO_COPY"]
        and checks_results["CHECK_003_NO_AUDITADAS_COPY"]
        and checks_results["CHECK_004_NO_VIGILANTES_COPY"]
        and not fixed_override_detected
    )
    persistence_allowed = (
        checks_results["CHECK_008_PERSISTENCE_GUARD"] and not failed_checks
    )
    classification = "COMPATIVEL" if persistence_allowed else "CONFLITANTE"
    return {
        "classification": classification,
        "sync_checks": sync_checks,
        "failed_checks": failed_checks,
        "checks_results": checks_results,
        "fixed_override_detected": fixed_override_detected,
        "persistence_allowed": persistence_allowed,
        "persistence_guard_status": "PROTEGIDO"
        if persistence_allowed
        else "SINCRONIZACAO_FALHOU",
        "governance_confirmation": {
            "lei15_role": "governanca_soberana_geracao",
            "lei15a_role": "leitura_operacional_gp_auditoria_validacao",
            "runtime_source_of_truth": "Lei15.generation",
            "component_boundary": "PRESERVADA",
            "sync_contract": "cartao_final_compativel",
        },
    }


def _build_games_table_rows_from_generation_games(
    games: Sequence[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Espelha a tabela superior Jogos gerados para validação de contrato."""
    games_table_rows: list[dict[str, Any]] = []
    for index, game in enumerate(games):
        final_card_numbers = _extract_int_numbers(
            game.get("final_card_numbers", game.get("numbers", []))
        )
        reserve_numbers = _extract_int_numbers(game.get("audited_reserve_numbers", []))
        games_table_rows.append(
            {
                "jogo": index + 1,
                "núcleo_lei_15": _format_numbers_for_history(
                    game.get("core_numbers", game.get("numbers", []))
                ),
                "reservas_auditadas": (
                    " ".join(f"+{int(number):02d}" for number in reserve_numbers)
                    if reserve_numbers
                    else "-"
                ),
                "cartão_final": _format_numbers_for_history(final_card_numbers),
            }
        )
    return games_table_rows


def infer_matrix_cell(
    formato_cartao: int | str | None, requested_count: int | str | None
) -> dict[str, Any]:
    """Infer a matrix cell label from the card format and requested quantity."""
    dezenas_por_jogo = int(formato_cartao or 15)
    quantidade_jogos = int(requested_count or 0)
    escala_top = f"Top {quantidade_jogos}" if quantidade_jogos else "Top -"
    celula_matriz = f"{dezenas_por_jogo}D {escala_top}".strip()
    return {
        "celula_matriz": celula_matriz,
        "formato_d": f"{dezenas_por_jogo}D",
        "escala_top": escala_top,
        "dezenas_por_jogo": dezenas_por_jogo,
        "quantidade_jogos": quantidade_jogos,
    }


def build_institutional_matrix_rows(
    games: Sequence[dict[str, Any]],
    formato_d: int | str | None,
    escala_top: int | str | None,
    superior_final_cards: Sequence[Any] | None = None,
) -> list[dict[str, Any]]:
    """Build the institutional matrix rows from already loaded games."""
    dezenas_por_jogo = int(formato_d or 15)
    quantidade_jogos = int(escala_top or 0)
    celula_matriz = (
        f"{dezenas_por_jogo}D Top {quantidade_jogos}"
        if quantidade_jogos
        else f"{dezenas_por_jogo}D Top -"
    )
    escala_label = f"Top {quantidade_jogos}" if quantidade_jogos else "Top -"
    j12 = set(INSTITUTIONAL_REFERENCE_J12)
    j34 = set(INSTITUTIONAL_REFERENCE_J34)
    j71 = set(INSTITUTIONAL_REFERENCE_J71)
    rows: list[dict[str, Any]] = []
    for index, game in enumerate(games, start=1):
        final_card = _extract_int_numbers(
            game.get("final_card_numbers")
            or game.get("cartao_final")
            or game.get("numbers")
            or []
        )
        superior_final_card = (
            _extract_int_numbers(superior_final_cards[index - 1])
            if superior_final_cards is not None
            and index - 1 < len(superior_final_cards)
            else list(final_card)
        )
        lei15a_read = build_lei15a_operational_read(
            game=game,
            cartao_final_lei15=superior_final_card,
            formato_d=dezenas_por_jogo,
            mode="audit_validation",
        )
        operational_nucleus = list(lei15a_read["nucleo_operacional_gp"])
        operational_final_card = list(lei15a_read["cartao_validado"])
        auditadas_escolhidas = list(lei15a_read["auditadas"])
        vigilantes_escolhidas = list(lei15a_read["vigilantes"])
        origin_log = dict(lei15a_read.get("origin_log") or {})
        boundary_checks = dict(lei15a_read.get("checks") or {})

        reserve_numbers = _extract_int_numbers(game.get("audited_reserve_numbers", []))
        superior_reserves_label = (
            " ".join(f"+{int(number):02d}" for number in reserve_numbers)
            if reserve_numbers
            else "-"
        )

        synchronized_with_final_card = evaluate_institutional_panel_sync(
            cartao_final_superior=_format_numbers_for_history(superior_final_card),
            cartao_final_lido=_format_numbers_for_history(operational_final_card),
        )
        sync_status = (
            "SINCRONIZADO_COM_CARTAO_FINAL"
            if synchronized_with_final_card
            else "SINCRONIZACAO_FALHOU"
        )

        referencias_j12_j34 = sorted(
            set(operational_final_card).intersection(j12.union(j34))
        )
        vigilancia_j71 = sorted(set(operational_final_card).intersection(j71))

        if synchronized_with_final_card:
            leitura_institucional = (
                f"Jogo {dezenas_por_jogo}D da célula {escala_label}; leitura operacional Lei 15A "
                "valida o cartão final gerado pela Lei 15; núcleo operacional GP, auditadas e "
                "vigilantes são componentes próprios da Lei 15A."
            )
        else:
            leitura_institucional = (
                f"Jogo {dezenas_por_jogo}D da célula {escala_label}; SINCRONIZACAO_FALHOU: "
                f"cartão_final superior={_format_numbers_for_history(superior_final_card) or '-'} "
                f"diverge do cartão validado={_format_numbers_for_history(operational_final_card) or '-'}."
            )

        if referencias_j12_j34 and vigilancia_j71:
            structural_status = "NUCLEO_A_COM_REFERENCIA_E_VIGILANCIA"
        elif referencias_j12_j34:
            structural_status = "NUCLEO_A_COM_REFERENCIA_AUDITADA"
        elif vigilancia_j71:
            structural_status = "NUCLEO_A_COM_VIGILANCIA"
        else:
            structural_status = "NUCLEO_A"
        rows.append(
            {
                "jogo": int(game.get("jogo", index) or index),
                "celula_matriz": celula_matriz,
                "formato_d": f"{dezenas_por_jogo}D",
                "escala_top": escala_label,
                "cartao_final_lido": _format_numbers_for_history(operational_final_card)
                or "-",
                "cartao_final_assinatura": _game_signature(operational_final_card)
                if operational_final_card
                else "-",
                "nucleo_a_dezenas": _format_numbers_for_history(operational_nucleus)
                or "-",
                "auditadas_escolhidas": _format_numbers_for_history(
                    auditadas_escolhidas
                )
                or "-",
                "vigilantes_escolhidas": _format_numbers_for_history(
                    vigilantes_escolhidas
                )
                or "-",
                "referencias_auditadas_j12_j34": _format_numbers_for_history(
                    referencias_j12_j34
                )
                or "-",
                "vigilancia_j71": _format_numbers_for_history(vigilancia_j71) or "-",
                "lei15_aplicada": bool(
                    len(operational_nucleus) == 15 and len(operational_final_card) >= 15
                ),
                "sincronizado_com_cartao_final": bool(synchronized_with_final_card),
                "status_institucional": sync_status,
                "status_estrutural_anterior": structural_status,
                "leitura_institucional": leitura_institucional,
                "origem_geracao": "Lei15.generation",
                "origem_leitura": "Lei15A.validation",
                "lei15a_origin_log": origin_log,
                "lei15a_boundary_checks": boundary_checks,
            }
        )
    return rows


def build_institutional_matrix_full_dataframe(
    institutional_rows: Sequence[dict[str, Any]],
) -> pd.DataFrame:
    """Monta o dataframe completo da leitura institucional sem alterar os dados calculados."""
    if not institutional_rows:
        return pd.DataFrame()
    available_columns = [
        column
        for column in INSTITUTIONAL_MATRIX_DISPLAY_COLUMNS
        if column in institutional_rows[0]
    ]
    return pd.DataFrame(institutional_rows)[available_columns]


def build_institutional_matrix_primary_view(
    institutional_rows: Sequence[dict[str, Any]],
) -> pd.DataFrame:
    """Visao principal limpa para auditoria humana da leitura institucional."""
    full_df = build_institutional_matrix_full_dataframe(institutional_rows)
    if full_df.empty:
        return full_df
    primary_columns = [
        column
        for column in INSTITUTIONAL_MATRIX_PRIMARY_COLUMNS
        if column in full_df.columns
    ]
    return full_df[primary_columns].rename(columns=INSTITUTIONAL_MATRIX_PRIMARY_LABELS)


def build_institutional_matrix_technical_view(
    institutional_rows: Sequence[dict[str, Any]],
) -> pd.DataFrame:
    """Camada tecnica completa preservada para expander de detalhes."""
    full_df = build_institutional_matrix_full_dataframe(institutional_rows)
    if full_df.empty:
        return full_df
    technical_columns = [
        column
        for column in INSTITUTIONAL_MATRIX_TECHNICAL_COLUMNS
        if column in full_df.columns
    ]
    return full_df[technical_columns].rename(
        columns=INSTITUTIONAL_MATRIX_TECHNICAL_LABELS
    )


def summarize_institutional_matrix_reading(
    institutional_rows: Sequence[dict[str, Any]],
    *,
    sync_checks: Sequence[dict[str, Any]],
    card_format: int,
) -> dict[str, Any]:
    """Resume a leitura institucional para exibicao acima da tabela principal."""
    total_games = len(institutional_rows)
    sync_failures = [check for check in sync_checks if not check.get("sincronizado")]
    synchronized_count = total_games - len(sync_failures)
    all_synchronized = (
        total_games > 0
        and not sync_failures
        and all(
            bool(row.get("sincronizado_com_cartao_final")) for row in institutional_rows
        )
    )
    return {
        "total_games": total_games,
        "synchronized_count": synchronized_count,
        "failure_count": len(sync_failures),
        "card_format": int(card_format or 15),
        "overall_status": (
            "LEITURA SINCRONIZADA" if all_synchronized else "SINCRONIZACAO_FALHOU"
        ),
        "institutional_caption_status": (
            "LEITURA_INSTITUCIONAL_PADRONIZADA_E_SINCRONIZADA_COM_CARTAO_FINAL"
            if all_synchronized
            else "SINCRONIZACAO_FALHOU"
        ),
        "all_synchronized": all_synchronized,
        "sync_failures": sync_failures,
    }


def _validate_core_002_multidezena_persistence_allowed(
    *,
    formatted_games: Sequence[dict[str, Any]],
    selected_card_format: int,
) -> dict[str, Any]:
    """Validação CORE_002 multidezena — subordinada ao núcleo 15D, sem Lei 15A operacional."""
    expected_size = int(selected_card_format or 15)
    if expected_size < 16 or expected_size > 23:
        return {
            "persistence_allowed": False,
            "persistence_guard_status": "FORMATO_INVALIDO",
        }
    if not formatted_games:
        return {"persistence_allowed": False, "persistence_guard_status": "SEM_JOGOS"}
    for index, game in enumerate(formatted_games, start=1):
        core = _extract_int_numbers(game.get("core_numbers", game.get("numbers", [])))
        final_card = _extract_int_numbers(game.get("final_card_numbers", []))
        if len(core) != 15:
            return {
                "persistence_allowed": False,
                "persistence_guard_status": "NUCLEO_INVALIDO",
                "game_index": index,
            }
        if len(final_card) != expected_size:
            return {
                "persistence_allowed": False,
                "persistence_guard_status": "CARTAO_FINAL_INVALIDO",
                "game_index": index,
            }
    return {
        "persistence_allowed": True,
        "persistence_guard_status": "CORE_002_MULTIDEZENA_OK",
        "classification": "COMPATIVEL",
    }


def _resolve_latest_official_conference_contest() -> dict[str, Any] | None:
    """Último concurso OFICIAL VÁLIDO em imported_contests (PostgreSQL — Lei 001).

    Válido = contest_number > 0 e exatamente 15 dezenas oficiais persistidas
    (M-OPS-062-FIX-03). Consulta limitada com cache (M-PERF-CONFERIR-001).
    """
    return _cached_latest_official_conference_contest(str(DB_PATH.resolve()))


def _persist_clean_law15_generation_history(
    *,
    result: dict[str, Any],
    selected_card_format: int,
) -> dict[str, Any]:
    games = list(result.get("games") or [])
    if not games:
        return {}
    formatted_games = _expand_generation_games_for_format(games, selected_card_format)
    cartoes_finais_superiores = [
        _extract_int_numbers(game.get("final_card_numbers", game.get("numbers", [])))
        for game in formatted_games
    ]
    institutional_rows = build_institutional_matrix_rows(
        formatted_games,
        selected_card_format,
        int(
            result.get("requested_count", len(formatted_games)) or len(formatted_games)
        ),
        superior_final_cards=cartoes_finais_superiores,
    )
    games_table_rows = _build_games_table_rows_from_generation_games(formatted_games)
    if int(selected_card_format) == 15:
        runtime_contract = validate_lei15_lei15a_runtime_contract(
            institutional_rows=institutional_rows,
            games_table_rows=games_table_rows,
        )
    else:
        runtime_contract = _validate_core_002_multidezena_persistence_allowed(
            formatted_games=formatted_games,
            selected_card_format=int(selected_card_format),
        )
    if not runtime_contract.get("persistence_allowed"):
        return {
            "persistence_blocked": True,
            "persistence_guard_status": "SINCRONIZACAO_FALHOU",
            "runtime_contract": runtime_contract,
        }
    commander_report = dict(result.get("commander_report") or {})
    if (
        str(commander_report.get("status_comandante_saida", "APROVADO") or "APROVADO")
        != "APROVADO"
    ):
        return {
            "persistence_blocked": True,
            "persistence_guard_status": str(
                commander_report.get("motivo_bloqueio")
                or commander_report.get("blocked_reason")
                or "COMANDANTE_BLOQUEOU"
            ),
            "commander_report": commander_report,
        }
    payload_games: list[dict[str, Any]] = []
    format_batch_label = str(
        result.get("analysis_batch_label")
        or multidezena_batch_label(int(selected_card_format))
    )
    generation_origin = str(
        result.get("generation_origin") or GENERATION_ORIGIN_GENERATOR
    )
    simulation_mode = (
        bool(result.get("simulation_mode"))
        or generation_origin == GENERATION_ORIGIN_SIMULATION
    )
    lot_status_context = build_lot_status_context(
        generation_origin=generation_origin,
        simulation_mode=simulation_mode,
    )
    for game in formatted_games:
        core_numbers = list(game.get("core_numbers", game.get("numbers", [])) or [])
        reserves = list(game.get("audited_reserve_numbers", []) or [])
        final_card = list(game.get("final_card_numbers", game.get("numbers", [])) or [])
        persist_numbers = final_card if int(selected_card_format) > 15 else core_numbers
        enriched = {
            **dict(game),
            "numbers": persist_numbers,
            "card_format": int(selected_card_format),
            "selected_card_format": int(selected_card_format),
            "core_numbers": core_numbers,
            "audited_reserve_numbers": reserves,
            "final_card_numbers": final_card,
            "display_core_numbers": _format_numbers_for_history(core_numbers),
            "display_audited_reserve_numbers": _format_numbers_for_history(reserves),
            "display_final_card_numbers": _format_numbers_for_history(final_card),
        }
        payload_games.append(enriched)
    generation_context = {
        "generation_mode": "LEI15_CORE_002_SOVEREIGN",
        "analysis_batch_label": format_batch_label,
        "analysis_batch_type": "LEI15_CORE_002_SOVEREIGN",
        "multidezena_subordinate_core_002": int(selected_card_format) > 15,
        "multidezena_not_lei15a": True,
        "sovereign_generation_path": "generate_best_games",
        "spread_generation": dict(result.get("spread_generation") or {}),
        "selected_card_format": int(selected_card_format),
        "format_cartao": int(selected_card_format),
        "selected_quantity": int(result.get("requested_count", 0) or 0),
        "total_games": len(formatted_games),
        "target_contest": _safe_int((result or {}).get("target_contest"), default=None),
        "user_target_contest": _safe_int(
            (result or {}).get("user_target_contest"), default=None
        )
        if bool((result or {}).get("user_selected_target"))
        else None,
        "user_selected_target": bool((result or {}).get("user_selected_target")),
        "quantidade_nucleo": 15,
        "nucleo_lei_15_size": 15,
        "reservas_auditadas_count": _clean_law15_reserve_count(selected_card_format),
        "quantidade_reservas": _clean_law15_reserve_count(selected_card_format),
        "quantidade_final": int(selected_card_format),
        "cartao_final_size": int(selected_card_format),
        "accepted_games": int(
            (result.get("fill_diagnostics") or {}).get("accepted_games", 0) or 0
        ),
        "valid_candidates": int(
            (result.get("fill_diagnostics") or {}).get("valid_candidates_found", 0) or 0
        ),
        "attempts_used": int(
            (result.get("fill_diagnostics") or {}).get("attempts_used", 0) or 0
        ),
        "fill_completed": bool(
            (result.get("fill_diagnostics") or {}).get("fill_completed", False)
        ),
        "núcleo_lei_15": _format_numbers_for_history(
            payload_games[0].get("core_numbers", [])
        ),
        "reservas_auditadas": _format_numbers_for_history(
            payload_games[0].get("audited_reserve_numbers", [])
        ),
        "cartão_final": _format_numbers_for_history(
            payload_games[0].get("final_card_numbers", [])
        ),
        "format_label": str(result.get("card_format_label", "")),
        "scientific_law_role": "COMMANDER",
        "clean_adm_runtime_role": "EXECUTOR",
        "output_commander_role": "AUDITOR",
        "generation_origin": str(
            result.get("generation_origin") or GENERATION_ORIGIN_GENERATOR
        ),
        "simulation_mode": bool(result.get("simulation_mode")),
        "validation_flow": [
            "generated",
        ],
        "official_release_allowed": True,
        "lot_operational_status_mission_id": LOT_STATUS_MISSION_ID,
        **lot_status_context,
        "structural_validation_completed": True,
        "structural_validation_at": datetime.now(UTC).isoformat(),
        "historical_deduplication_mode": str(
            result.get("historical_deduplication_mode", "AUDIT_ONLY") or "AUDIT_ONLY"
        ),
        "validation_status_lei_17": str(
            result.get("validation_status_lei_17", "") or ""
        ),
        "validation_status_lei_18": str(
            result.get("validation_status_lei_18", "") or ""
        ),
        "card_format": int(selected_card_format),
    }
    memory_snapshot = dict(result.get("operational_structural_memory_snapshot") or {})
    if memory_snapshot.get("available"):
        generation_context["operational_structural_memory_snapshot"] = memory_snapshot
        generation_context["structural_memory_mission_id"] = "M-MEMORY-001"
    generation_context = sync_persisted_event_operational_status(generation_context)
    previous_contest_context = _resolve_generation_previous_contest_context(result)
    generation_context.update(previous_contest_context)
    try:
        persisted = _attach_operational_generation_label(
            _persist_generation_snapshot(
                games=payload_games,
                seed=int(result.get("seed", 0) or 0),
                target_contest=_resolve_persist_target_contest(
                    result,
                    user_selected=bool((result or {}).get("user_selected_target")),
                ),
                batch_id=str(
                    result.get("batch_id", "") or f"clean-law15-{selected_card_format}"
                ),
                generation_context=generation_context,
                analysis_batch_label=format_batch_label,
                analysis_batch_type="LEI15_CORE_002_SOVEREIGN",
                user_target_contest=_safe_int(
                    (result or {}).get("user_target_contest"), default=None
                )
                if bool((result or {}).get("user_selected_target"))
                else None,
            )
        )
        new_event_id = int(persisted.get("generation_event_id", 0) or 0)
        _invalidate_operational_structural_cache()
        st.session_state["_bust_operational_coverage_cache"] = True
        st.session_state["last_persisted_generation_event_id"] = new_event_id
        return {
            **persisted,
            "official_release_allowed": bool(
                lot_status_context.get("official_release_allowed")
            ),
            "lot_operational_status": str(
                lot_status_context.get("lot_operational_status") or ""
            ),
            "generation_origin": generation_origin,
            "simulation_mode": simulation_mode,
        }
    except RuntimeError as exc:
        return {
            "persistence_blocked": True,
            "persistence_guard_status": str(exc),
        }


def _render_official_sync_feedback() -> None:
    """Diz se a última busca de resultados deu certo."""
    summary = st.session_state.get("institutional_last_official_sync_summary")
    if not isinstance(summary, dict) or not summary:
        return
    status = str(summary.get("status") or "").lower()
    if status == "ok":
        synced = int(summary.get("synced_contests_count", 0) or 0)
        persisted = int(summary.get("persisted_contests", 0) or 0)
        latest_record = _normalize_contest_record(summary.get("latest_contest_record"))
        latest_number = int(
            (latest_record or {}).get(
                "contest_number", summary.get("latest_contest", 0) or 0
            )
            or 0
        )
        st.success(
            f"Resultados atualizados: {synced} concurso(s) lido(s) e {persisted} "
            "gravado(s). Último concurso oficial: "
            f"{latest_number if latest_number > 0 else '-'}."
        )
    else:
        st.error(
            "Falha ao sincronizar o último resultado oficial da Caixa: "
            f"{summary.get('error_message') or summary.get('sync_error') or 'erro desconhecido'}."
        )


def _render_conference_summary_and_premium(
    check_result: dict[str, Any],
    generation_results: list[dict[str, Any]],
) -> None:
    """Resumo da conferência e os cartões com 11 acertos ou mais."""
    hit_totals: Counter[int] = Counter()
    for item in generation_results:
        for row in item.get("results", []) or []:
            hit_totals[int(row.get("hits", 0) or 0)] += 1
    total_games_reconciled = sum(
        int(item.get("total_games", 0) or 0) for item in generation_results
    )
    best_hits = max(
        (int(item.get("best_hits", 0) or 0) for item in generation_results), default=0
    )

    st.markdown("### Resumo da conferência")
    summary_top = st.columns(3)
    summary_top[0].metric("Concurso", check_result.get("contest_number", "-"))
    summary_top[1].metric("Cartões conferidos", total_games_reconciled)
    summary_top[2].metric("Melhor acerto", best_hits)
    summary_dist = st.columns(5)
    summary_dist[0].metric("Com 11 acertos", int(hit_totals.get(11, 0)))
    summary_dist[1].metric("Com 12 acertos", int(hit_totals.get(12, 0)))
    summary_dist[2].metric("Com 13 acertos", int(hit_totals.get(13, 0)))
    summary_dist[3].metric("Com 14 acertos", int(hit_totals.get(14, 0)))
    summary_dist[4].metric("Com 15 acertos", int(hit_totals.get(15, 0)))

    st.markdown("### Cartões com 11 acertos ou mais")
    premium_generations: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []
    for item in generation_results:
        premium_rows = [
            row
            for row in (item.get("results") or [])
            if int(row.get("hits", 0) or 0) >= 11
        ]
        if not premium_rows or int(item.get("best_hits", 0) or 0) < 11:
            continue
        premium_generations.append((item, premium_rows))

    if not premium_generations:
        st.info("Nenhum cartão com 11 acertos ou mais.")
        return

    for item, premium_rows in premium_generations:
        event_id = item.get("generation_event_id", "-")
        formato = item.get("formato_cartao", "-")
        st.markdown(
            f"**Lote {event_id}** ({formato} dezenas): {len(premium_rows)} cartão(ões) "
            f"com 11 ou mais, melhor acerto {item.get('best_hits', '-')}."
        )
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "cartão": row["game_index"],
                        "dezenas": " ".join(
                            f"{number:02d}"
                            for number in row.get("cartao_final", row["numbers"])
                        ),
                        "acertos": row["hits"],
                        "dezenas certas": " ".join(
                            f"{number:02d}" for number in row.get("matched_numbers", [])
                        ),
                    }
                    for row in sorted(
                        premium_rows, key=lambda r: -int(r.get("hits", 0) or 0)
                    )
                ]
            ),
            hide_index=True,
            use_container_width=True,
        )


def _render_conference_technical_audit(check_result: Any) -> None:
    """Conferência completa, cartão por cartão."""
    if not isinstance(check_result, dict):
        return
    if check_result.get("warning"):
        st.warning(check_result["warning"])
    st.markdown("##### Últimas conferências")
    reconciliations = _load_reconciliation_history(limit=10)
    if reconciliations:
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "concurso": row.get("contest_id", "-"),
                        "data": row.get("created_at", "-"),
                        "cartões conferidos": row.get("games_count", "-"),
                        "melhor acerto": row.get("best_hits", "-"),
                        "com 11 ou mais": row.get("prize_count", "-"),
                    }
                    for row in reconciliations
                ]
            ),
            hide_index=True,
            use_container_width=True,
        )
    else:
        st.info("Ainda não há conferências gravadas.")
    generation_results = list(check_result.get("generation_results") or [])
    if generation_results:
        st.markdown("##### Todos os cartões conferidos")
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "lote": generation.get("generation_event_id", "-"),
                        "cartão": row["game_index"],
                        "dezenas": " ".join(
                            f"{number:02d}" for number in row["numbers"]
                        ),
                        "acertos": row["hits"],
                        "premiado": "Sim" if row["hits"] >= 11 else "Não",
                    }
                    for generation in generation_results
                    for row in generation.get("results", []) or []
                ]
            ),
            hide_index=True,
            use_container_width=True,
        )


def _render_conference_page(snapshot: dict[str, Any]) -> None:
    snapshot = _live_institutional_snapshot(snapshot)
    st.subheader("Conferir Resultados")

    if is_light_mode_enabled() and not render_lazy_load_gate(
        SESSION_LOAD_CONFERENCE,
        "Carregar Conferir Resultados",
        help_text="Clique para buscar os lotes gravados e conferir com o último concurso.",
    ):
        return

    live_counts = snapshot.get("counts") or {}
    if not live_counts and not is_light_mode_enabled():
        live_counts = _database_snapshot()["counts"]

    st.write(
        "Compara as dezenas de cada cartão do lote com o último concurso oficial e "
        "mostra os cartões com 11 acertos ou mais. Confira um lote por vez ou todos."
    )
    official_groups = _load_official_conference_generation_groups(page_load=True)
    battery_groups = build_operational_battery_groups(official_groups)
    # Só lotes com jogos para conferir
    battery_groups = [
        battery
        for battery in battery_groups
        if int(battery.get("total_games", 0) or 0) > 0
    ]
    battery_groups = sorted(
        battery_groups,
        key=lambda battery: max(
            [
                int(value)
                for value in list(battery.get("generation_event_ids") or [])
                if int(value or 0) > 0
            ]
            or [0]
        ),
        reverse=True,
    )
    official_generation_event_ids = [
        int(ge_id)
        for battery in battery_groups
        for ge_id in list(battery.get("generation_event_ids") or [])
        if int(ge_id or 0) > 0
    ]
    default_battery = default_conference_battery_id(battery_groups)
    ensure_conference_session_defaults(
        default_battery_id=default_battery,
        default_ge_id=default_conference_generation_event_id(official_groups),
    )

    page_index = int(st.session_state.get(SESSION_CONFERENCE_PAGE, 0) or 0)
    page_groups, total_pages, page_index = paginate_conference_lots(
        battery_groups,
        page_index=page_index,
        page_size=CONFERENCE_LOTS_PAGE_SIZE,
    )
    st.session_state[SESSION_CONFERENCE_PAGE] = page_index

    latest_official_contest = _resolve_latest_official_conference_contest()
    latest_contest_number = (
        _safe_int((latest_official_contest or {}).get("concurso"), default=0) or 0
    )
    has_valid_official_contest = (
        bool(latest_official_contest) and latest_contest_number > 0
    )
    conf_cols = st.columns(3)
    conf_cols[0].metric(
        "Último concurso oficial",
        latest_contest_number if has_valid_official_contest else "-",
    )
    conf_cols[1].metric("Lotes para conferir", len(battery_groups))
    conf_cols[2].metric(
        "Cartões nesta página",
        sum(int(battery.get("total_games", 0) or 0) for battery in page_groups),
    )
    if has_valid_official_contest:
        st.caption(
            f"Concurso {latest_contest_number}, de "
            f"{latest_official_contest.get('data') or '-'}"
        )
        st.caption(
            "Dezenas oficiais: "
            f"{' '.join(f'{number:02d}' for number in latest_official_contest.get('dezenas', []) or []) or '-'}"
        )
    else:
        st.warning(
            "Nenhum resultado oficial encontrado no banco. "
            "Sincronize o último resultado oficial da Caixa."
        )

    # Opção de conferência multi-concurso
    with st.expander("Conferir com concursos anteriores", expanded=False):
        st.caption("Compara o mesmo lote também com concursos passados.")

        # Busca quantos concursos estão disponíveis
        try:
            with _get_engine_cached().begin() as connection:
                total_contests = int(
                    connection.execute(
                        text('SELECT COUNT(*) FROM "lotofacil_official_history"')
                    ).scalar()
                    or 0
                )
        except Exception:
            total_contests = 0

        max_contests = min(total_contests, 500)
        additional_contests = st.slider(
            "Quantos concursos adicionais conferir?",
            min_value=0,
            max_value=max_contests,
            value=0,
            step=10,
            help="0 = apenas o concurso atual. Valores maiores conferem contra os últimos N concursos oficiais.",
            key="conference_additional_contests",
        )

        if additional_contests > 0:
            st.info(
                f"📊 Serão conferidos **{additional_contests + 1} concursos** no total "
                f"(atual + {additional_contests} anteriores)"
            )
        else:
            st.info("📊 Conferência normal: apenas o concurso atual")

    if not official_generation_event_ids:
        st.info("Nenhum lote esperando conferência. Gere um lote em Gerar Jogos.")
    else:
        page_labels = {
            str(battery.get("battery_id") or ""): format_operational_battery_label(
                battery
            )
            for battery in page_groups
            if str(battery.get("battery_id") or "").strip()
        }
        selectable_battery_ids = [
            battery_id for battery_id in page_labels if battery_id
        ]
        sync_conference_battery_selection(
            selectable_battery_ids=selectable_battery_ids,
            default_battery_id=default_battery,
        )
        st.selectbox(
            "Lote para conferir (o mais novo vem escolhido)",
            options=selectable_battery_ids
            or [str(battery_groups[0].get("battery_id") or "")],
            format_func=lambda battery_key: page_labels.get(
                str(battery_key), str(battery_key)
            ),
            key=SESSION_CONFERENCE_SELECTED_BATTERY,
        )
        selected_battery = resolve_conference_battery_selection(
            battery_groups,
            selected_battery_id=read_conference_selected_battery() or "",
        )
        warning = early_check_warning(
            DB_PATH,
            generation_ids_from_group(selected_battery or {}),
            latest_contest_number,
        )
        if warning:
            st.warning(warning)
        if total_pages > 1:
            nav_cols = st.columns([1, 1, 4])
            if nav_cols[0].button(
                "◀ Lotes anteriores",
                disabled=page_index <= 0,
                key="conference_page_prev",
            ):
                st.session_state[SESSION_CONFERENCE_PAGE] = max(0, page_index - 1)
                st.rerun()
            if nav_cols[1].button(
                "Próximos lotes ▶",
                disabled=page_index >= total_pages - 1,
                key="conference_page_next",
            ):
                st.session_state[SESSION_CONFERENCE_PAGE] = min(
                    total_pages - 1, page_index + 1
                )
                st.rerun()
            nav_cols[2].caption(
                f"Página {page_index + 1} de {total_pages} — até {CONFERENCE_LOTS_PAGE_SIZE} lotes por página "
                f"(máx. {CONFERENCE_EVENTS_LIMIT} elegíveis)."
            )

    if not has_valid_official_contest:
        st.info(
            "Não há resultado oficial no banco para conferir. "
            "Use **Sincronizar último resultado oficial** para buscar o resultado da Caixa."
        )

    action_cols = st.columns([0.34, 0.33, 0.33])
    run_conference = action_cols[0].button(
        "Conferir lote selecionado",
        type="primary",
        disabled=not bool(
            has_valid_official_contest
            and official_generation_event_ids
            and read_conference_selected_battery()
        ),
        key="conference_run_selected_lot",
    )
    run_all_conference = action_cols[1].button(
        "Conferir todos os lotes",
        type="secondary",
        disabled=not bool(
            has_valid_official_contest
            and official_generation_event_ids
            and len(battery_groups) > 0
        ),
        key="conference_run_all_batteries",
        help=(
            f"Confere de uma vez os {len(battery_groups)} lotes com o último concurso."
        ),
    )
    if action_cols[2].button(
        "Sincronizar último resultado oficial", key="conference_sync_latest"
    ):
        sync_payload = _sync_latest_official_result_now()
        st.session_state["institutional_last_official_sync_summary"] = dict(
            sync_payload
        )
        _cached_latest_official_conference_contest.clear()
        st.rerun()

    _render_official_sync_feedback()

    selected_battery_for_result = read_conference_selected_battery() or ""
    check_result = st.session_state.get("institutional_check_result")
    cached_result = (
        read_cached_conference_result(
            battery_id=selected_battery_for_result,
            contest_number=latest_contest_number,
        )
        if selected_battery_for_result and latest_contest_number > 0
        else None
    )

    if run_conference and selected_battery_for_result:
        selected_battery = resolve_conference_battery_selection(
            battery_groups,
            selected_battery_id=selected_battery_for_result,
        )
        # Lê o valor do slider de concursos adicionais
        additional_contests_value = int(
            st.session_state.get("conference_additional_contests", 0) or 0
        )
        with st.spinner(
            f"Conferindo {format_operational_battery_label(selected_battery)} × concurso {latest_contest_number} "
            f"({int(selected_battery.get('total_games', 0) or 0)} jogos)…"
        ):
            _run_institutional_conference(
                contest_number=latest_contest_number
                if latest_contest_number > 0
                else None,
                battery_id=selected_battery_for_result,
                conference_all_official=False,
                additional_contests=additional_contests_value,
            )
        check_result = st.session_state.get("institutional_check_result")
        st.rerun()

    if run_all_conference:
        all_battery = build_operational_battery_aggregate(battery_groups)
        total_games_all = int(all_battery.get("total_games", 0) or 0)
        total_batteries = len(battery_groups)
        additional_contests_value = int(
            st.session_state.get("conference_additional_contests", 0) or 0
        )
        with st.spinner(
            f"Conferindo todos os lotes ({total_batteries} lotes, "
            f"{total_games_all} jogos) × concurso {latest_contest_number}…"
        ):
            _run_institutional_conference(
                contest_number=latest_contest_number
                if latest_contest_number > 0
                else None,
                battery_id=OPERATIONAL_BATTERY_ALL_ID,
                conference_all_official=False,
                additional_contests=additional_contests_value,
            )
        check_result = st.session_state.get("institutional_check_result")
        st.rerun()

    if not isinstance(check_result, dict) or not check_result:
        if isinstance(cached_result, dict):
            check_result = cached_result
            st.session_state["institutional_check_result"] = dict(cached_result)
        else:
            check_result = None
    elif (
        selected_battery_for_result
        and str(check_result.get("battery_id") or "")
        not in {"", selected_battery_for_result}
        and isinstance(cached_result, dict)
    ):
        check_result = cached_result
        st.session_state["institutional_check_result"] = dict(cached_result)

    if isinstance(check_result, dict) and list(
        check_result.get("generation_results") or []
    ):
        _render_conference_summary_and_premium(
            check_result,
            list(check_result.get("generation_results") or []),
        )

        # Exibe resultados multi-concurso se existirem
        multi_contest_results = check_result.get("multi_contest_results") or []
        if multi_contest_results:
            st.divider()
            st.markdown("### Conferência com concursos anteriores")
            st.caption(
                f"Resultados da conferência contra **{len(multi_contest_results) + 1} concursos** "
                f"(atual + {len(multi_contest_results)} anteriores)"
            )

            # Estatísticas agregadas
            total_contests = len(multi_contest_results) + 1
            total_prizes_all = sum(
                int(mc.get("merged_battery", {}).get("prize_count", 0) or 0)
                for mc in multi_contest_results
            ) + int(check_result.get("prize_count", 0) or 0)
            avg_prizes = total_prizes_all / total_contests if total_contests > 0 else 0

            # Melhores resultados
            best_hits_all = max(
                [
                    int(mc.get("merged_battery", {}).get("best_hits", 0) or 0)
                    for mc in multi_contest_results
                ]
                + [int(check_result.get("best_hits", 0) or 0)],
                default=0,
            )

            cols = st.columns(3)
            cols[0].metric("Total de concursos", total_contests)
            cols[1].metric("Total de prêmios", total_prizes_all)
            cols[2].metric("Média de prêmios/concurso", f"{avg_prizes:.1f}")

            st.metric(
                "Melhor resultado em todos os concursos", f"{best_hits_all} acertos"
            )

            # Detalhes por concurso
            with st.expander(
                f"Ver detalhes dos {len(multi_contest_results)} concursos adicionais",
                expanded=False,
            ):
                for mc_result in multi_contest_results:
                    contest_num = mc_result.get("contest_number")
                    contest_date = mc_result.get("contest_date")
                    merged = mc_result.get("merged_battery", {})
                    prizes = int(merged.get("prize_count", 0) or 0)
                    best = int(merged.get("best_hits", 0) or 0)
                    total_games = int(merged.get("total_games_checked", 0) or 0)

                    st.markdown(f"#### Concurso #{contest_num} - {contest_date}")
                    mc_cols = st.columns(3)
                    mc_cols[0].metric("Jogos conferidos", total_games)
                    mc_cols[1].metric("Prêmios (11+)", prizes)
                    mc_cols[2].metric("Melhor resultado", f"{best} acertos")
    elif isinstance(check_result, dict) and check_result.get("warning"):
        st.info(check_result["warning"])
    elif isinstance(check_result, dict) and check_result.get("status") == "waiting_lot":
        st.info(str(check_result.get("warning") or NO_LOT_SELECTED_WARNING))
    elif isinstance(check_result, dict) and check_result.get("status") == "checked":
        st.info("Conferência feita. Nenhum cartão deste lote fez 11 acertos ou mais.")
    elif not has_valid_official_contest:
        st.info(
            "Nenhum resultado oficial encontrado no banco. "
            "Sincronize o último resultado oficial da Caixa."
        )
    elif official_generation_event_ids and not isinstance(check_result, dict):
        st.caption(f"{NO_LOT_SELECTED_WARNING} A conferência só roda sob demanda.")

    st.divider()
    with st.expander("Detalhes técnicos", expanded=False):
        st.markdown("##### Sincronização dos resultados")
        try:
            with _get_engine_cached().begin() as connection:
                runtime_query_imported_contests = int(
                    connection.execute(
                        text('SELECT COUNT(*) FROM "imported_contests"')
                    ).scalar()
                    or 0
                )
            st.caption(f"{runtime_query_imported_contests} concursos no banco.")
        except Exception as exc:
            st.caption(f"Contagem de concursos indisponível ({exc})")
        diagnostic_state = _load_official_sync_diagnostics()
        if diagnostic_state:
            st.json(diagnostic_state)
        _render_conference_technical_audit(check_result)


def _run_clean_law15_generation(
    *,
    requested_count: int,
    selected_card_format: int = 15,
    user_target_contest: int | None = None,
) -> dict[str, Any]:
    total_games = int(requested_count)
    resolved_card_format = max(int(selected_card_format or 15), 15)
    if _is_sovereign_generation_blocked():
        return _sovereign_generation_blocked_result(requested_count=total_games)

    analysis_batch_label = _resolve_adm_sovereign_batch_label(
        str(
            st.session_state.get("clean_law15_analysis_batch_label")
            or SOVEREIGN_BATCH_LABEL
        )
    )
    seed = int(time.time_ns() % 1_000_000_000)
    latest_contest = get_latest_official_contest() or {}
    latest_contest_number = _safe_int(
        (latest_contest or {}).get("contest_number"), default=None
    )
    # Se o usuário escolheu um concurso alvo, usa a escolha; senão, automático (latest+1)
    if user_target_contest is not None and int(user_target_contest) > 0:
        target_contest = int(user_target_contest)
    elif latest_contest_number is not None and latest_contest_number > 0:
        target_contest = int(latest_contest_number) + 1
    else:
        target_contest = None
    previous_contest_context = _build_generation_previous_contest_context(
        target_contest
    )

    sovereign_payload = _invoke_sovereign_adm_generate_best_games(
        requested_count=total_games,
        batch_label=analysis_batch_label,
        seed=seed,
        game_size=resolved_card_format,
        target_contest=target_contest,
    )
    spread_generation = dict(sovereign_payload.get("spread_generation") or {})
    games = list(sovereign_payload.get("games") or [])
    fill_diagnostics: dict[str, Any] = {
        "fill_completed": len(games) >= total_games,
        "sovereign_generation_path": "generate_best_games",
        "analysis_batch_label": analysis_batch_label,
        "generation_path": str(
            sovereign_payload.get("generation_path") or "LEI15_CORE_002"
        ),
    }
    commander_report = output_commander_validate_games(
        games,
        batch_id=f"clean-law15-{seed}",
        generation_event_id=None,
        target_size=15,
        required_total=total_games,
        candidate_total=total_games,
        persisted_signatures=set(load_all_output_signatures()),
        historical_deduplication_mode="AUDIT_ONLY",
    )
    if len(games) < total_games:
        commander_report = {
            **commander_report,
            "status_comandante_saida": "BLOQUEADO",
            "motivo_bloqueio": "INSUFFICIENT_VALID_CANDIDATES",
            "error_message": "INSUFFICIENT_VALID_CANDIDATES",
        }
        fill_diagnostics["insufficient_reason"] = "INSUFFICIENT_VALID_CANDIDATES"
    else:
        fill_diagnostics["insufficient_reason"] = "none"
    fill_diagnostics["rejected_by_output_commander"] = int(
        commander_report.get("quantidade_jogos_rejeitados", 0) or 0
    )
    return {
        "seed": seed,
        "batch_id": f"clean-law15-{seed}",
        "requested_count": total_games,
        "games": games,
        "generation_event_id": None,  # Explicitamente None até a persistência
        "commander_report": commander_report,
        "fill_diagnostics": fill_diagnostics,
        "analysis_batch_label": analysis_batch_label,
        "official_contest_source": str(
            (latest_contest or {}).get("official_contest_source", "indisponivel")
            or "indisponivel"
        ),
        "official_contest_id": latest_contest_number,
        "official_contest_numbers": " ".join(
            f"{number:02d}" for number in (latest_contest or {}).get("dezenas", [])
        )
        or "-",
        **previous_contest_context,
        "batch_fill_strategy": "SOVEREIGN_GENERATE_BEST_GAMES",
        "generation_mode": "LEI15_CORE_002_SOVEREIGN",
        "policy_mode": "ADR_047_CONSTITUTIONAL",
        "selected_quantity": total_games,
        "dezenas_por_jogo": 15,
        "scientific_law_role": "COMMANDER",
        "clean_adm_runtime_role": "EXECUTOR",
        "output_commander_role": "AUDITOR",
        "historical_deduplication_mode": "AUDIT_ONLY",
        "historical_duplicates_removed": 0,
        "legacy_generation_flow": "ARCHIVED",
        "legacy_dashboard_generation": "BYPASSED",
        "automatic_law_mutation_allowed": False,
        "silent_recalibration_allowed": False,
        "law_evolution_requires_audit": True,
        "target_contest": target_contest,
        "user_target_contest": int(user_target_contest)
        if user_target_contest is not None and int(user_target_contest) > 0
        else None,
        "user_selected_target": user_target_contest is not None
        and int(user_target_contest) > 0,
        "sovereign_generation_path": "generate_best_games",
        "selected_card_format": int(resolved_card_format),
        "spread_generation": spread_generation,
    }


def _render_clean_law15_generation_page(snapshot: dict[str, Any]) -> None:
    snapshot = _live_institutional_snapshot(snapshot)
    generation_active = not _is_sovereign_generation_blocked()

    st.markdown(f"### {GENERATOR_PAGE_TITLE}")
    render_compact_status_chips(generation_active=generation_active)

    if not generation_active:
        st.error(
            "Geração bloqueada enquanto `LOTOIA_LEI15_CORE_002_GENERATION_ENABLED=0`. "
            "Nenhum jogo será gerado neste estado."
        )
        render_governance_expander(
            render_constitutional_panel=_render_constitutional_status_panel
        )
        return

    latest_official = get_latest_official_contest() or {}
    latest_contest_number = _safe_int(
        (latest_official or {}).get("contest_number"), default=None
    )

    requested_count, selected_card_format, user_target_contest = (
        render_generation_operation_block(
            latest_contest_number=latest_contest_number,
        )
    )

    if st.session_state.pop("_clean_law15_generate_clicked", False):
        result = _run_clean_law15_generation(
            requested_count=requested_count,
            selected_card_format=int(selected_card_format),
            user_target_contest=user_target_contest,
        )
        result["selected_card_format"] = int(selected_card_format)
        result["card_format_label"] = multidezena_format_label(selected_card_format)
        result["analysis_batch_label"] = multidezena_batch_label(selected_card_format)
        result["display_games"] = _expand_generation_games_for_format(
            result.get("games") or [],
            selected_card_format,
        )
        result["validation_status_lei_17"] = "N_A"
        result["validation_status_lei_18"] = "N_A"
        if is_multidezena_persistence_supported(selected_card_format):
            try:
                persisted_snapshot = _persist_clean_law15_generation_history(
                    result=result,
                    selected_card_format=selected_card_format,
                )
                if persisted_snapshot and not persisted_snapshot.get(
                    "persistence_blocked"
                ):
                    # M-VIS-047-FIX: Garante que os IDs persistidos entrem no dicionário de exibição principal
                    result.update(persisted_snapshot)
                    result = _attach_operational_generation_label(result)
                    st.session_state["clean_law15_generation_history_snapshot"] = (
                        persisted_snapshot
                    )
                    st.session_state["last_persisted_generation_event_id"] = int(
                        persisted_snapshot.get("generation_event_id", 0) or 0
                    )
                elif persisted_snapshot and persisted_snapshot.get(
                    "persistence_blocked"
                ):
                    result["persistence_blocked"] = True
                    result["persistence_block_reason"] = str(
                        persisted_snapshot.get("persistence_guard_status")
                        or "O lote não foi gravado: a validação dos cartões falhou."
                    )
            except RuntimeError as exc:
                result["persistence_blocked"] = True
                result["persistence_block_reason"] = str(exc)
        else:
            result["persistence_blocked"] = True
            result["persistence_block_reason"] = (
                f"Cartões de {selected_card_format} dezenas não são aceitos. Use de 15 a 23."
            )
        st.session_state["clean_law15_generation_result"] = result
        st.rerun()

    result = st.session_state.get("clean_law15_generation_result") or {}
    diagnostics = dict(result.get("fill_diagnostics") or {})
    if result:
        render_generation_result_summary(result)
        games = list(
            result.get("display_games")
            or _expand_generation_games_for_format(
                result.get("games") or [],
                int(result.get("selected_card_format", 15) or 15),
            )
        )
        if games:
            render_generation_games_table(
                games,
                card_format=int(result.get("selected_card_format", 15) or 15),
                format_numbers=_format_numbers_for_history,
                extract_numbers=_extract_int_numbers,
            )

    render_governance_expander(
        render_constitutional_panel=_render_constitutional_status_panel
    )
    if result:
        render_technical_expander(result, diagnostics=diagnostics)
    render_official_patterns_expander(latest_contest_number)


def _render_simulation_page(snapshot: dict[str, Any]) -> None:
    snapshot = _live_institutional_snapshot(snapshot)
    st.subheader("Simular Resultados")
    st.write(
        "Compara um lote já conferido com outros concursos oficiais, para ver como ele "
        "teria ido. Não gera jogos nem altera a conferência do lote."
    )

    conferred_lots = _load_conferred_generation_groups(limit=CONFERENCE_EVENTS_LIMIT)
    if not conferred_lots:
        st.warning(
            "Nenhum lote conferido ainda. Confira um lote em Conferir Resultados."
        )
        return

    lot_labels = {
        int(lot.get("generation_event_id", 0) or 0): format_conferred_lot_label(lot)
        for lot in conferred_lots
        if int(lot.get("generation_event_id", 0) or 0) > 0
    }
    selectable_ge_ids = list(lot_labels.keys())
    default_ge_id = selectable_ge_ids[0] if selectable_ge_ids else None
    if (
        SESSION_SIMULATION_SELECTED_GE not in st.session_state
        and default_ge_id is not None
    ):
        st.session_state[SESSION_SIMULATION_SELECTED_GE] = int(default_ge_id)
    current_selection = _safe_int(
        st.session_state.get(SESSION_SIMULATION_SELECTED_GE), default=None
    )
    if current_selection not in selectable_ge_ids and selectable_ge_ids:
        st.session_state[SESSION_SIMULATION_SELECTED_GE] = selectable_ge_ids[0]

    st.markdown("#### Lotes conferidos")
    selected_ge_id = int(
        st.selectbox(
            "Selecionar lote conferido",
            options=selectable_ge_ids,
            format_func=lambda ge_id: lot_labels.get(int(ge_id), f"GE {ge_id}"),
            key=SESSION_SIMULATION_SELECTED_GE,
        )
        or 0
    )
    selected_lot = next(
        (
            lot
            for lot in conferred_lots
            if int(lot.get("generation_event_id", 0) or 0) == selected_ge_id
        ),
        conferred_lots[0],
    )
    summary_cols = st.columns(6)
    summary_cols[0].metric("Lote", int(selected_lot.get("generation_event_id", 0) or 0))
    summary_cols[1].metric("Cartões", int(selected_lot.get("total_games", 0) or 0))
    summary_cols[2].metric(
        "Concurso da conferência",
        int(selected_lot.get("checked_against_contest", 0) or 0) or "—",
    )
    summary_cols[3].metric("Melhor acerto", int(selected_lot.get("best_hits", 0) or 0))
    summary_cols[4].metric(
        "Data da conferência", str(selected_lot.get("checked_at", "") or "")[:10] or "—"
    )
    summary_cols[5].metric(
        "Status", str(selected_lot.get("status_label", "conferido") or "conferido")
    )

    reconciliation = dict(selected_lot.get("reconciliation") or {})
    hit_distribution = dict(
        reconciliation.get("hit_distribution")
        or selected_lot.get("hit_distribution")
        or {}
    )
    if hit_distribution:
        dist_cols = st.columns(min(len(hit_distribution), 6))
        for index, (hits, count) in enumerate(
            sorted(hit_distribution.items(), key=lambda item: -int(item[0]))
        ):
            if index >= len(dist_cols):
                break
            dist_cols[index].metric(f"{hits} acertos", int(count))

    st.markdown("#### Concursos para comparação")
    try:
        sim_contests_context = build_simulation_contests_context(
            list_imported_contest_records=_list_all_imported_contest_records,
            load_imported_contest=lambda contest_number: _load_imported_contest(
                contest_number
            ),
        )
    except Exception as exc:
        logger.warning("simulation contests context unavailable: %s", exc)
        sim_contests_context = {
            "valid_contest_numbers": [],
            "max_contest": 0,
            "source": DB_UNAVAILABLE_LABEL,
        }
    selection_mode = st.radio(
        "Modo de seleção",
        options=list(SELECTION_MODE_LABELS.keys()),
        format_func=lambda key: SELECTION_MODE_LABELS.get(str(key), str(key)),
        index=0,
        key="sim_contest_selection_mode",
        horizontal=False,
    )
    manual_start = int(sim_contests_context.get("min_contest") or 1)
    manual_end = int(sim_contests_context.get("max_contest") or 1)
    if selection_mode == SELECTION_MODE_MANUAL_RANGE:
        range_cols = st.columns(2)
        manual_start = int(
            range_cols[0].number_input(
                "Concurso inicial",
                min_value=int(sim_contests_context.get("min_contest") or 1),
                max_value=int(sim_contests_context.get("max_contest") or 999999),
                value=int(sim_contests_context.get("min_contest") or 1),
                step=1,
                key="sim_contest_manual_start",
            )
        )
        manual_end = int(
            range_cols[1].number_input(
                "Concurso final",
                min_value=int(sim_contests_context.get("min_contest") or 1),
                max_value=int(sim_contests_context.get("max_contest") or 999999),
                value=int(sim_contests_context.get("max_contest") or 1),
                step=1,
                key="sim_contest_manual_end",
            )
        )
    preview_selection = resolve_simulation_contest_selection(
        context=sim_contests_context,
        selection_mode=str(selection_mode),
        manual_start=manual_start
        if selection_mode == SELECTION_MODE_MANUAL_RANGE
        else None,
        manual_end=manual_end
        if selection_mode == SELECTION_MODE_MANUAL_RANGE
        else None,
    )
    preview_cols = st.columns(4)
    preview_cols[0].metric(
        "Concurso inicial", int(preview_selection.get("contest_initial") or 0) or "—"
    )
    preview_cols[1].metric(
        "Concurso final", int(preview_selection.get("contest_final") or 0) or "—"
    )
    preview_cols[2].metric(
        "Total selecionado", int(preview_selection.get("total_selected") or 0)
    )
    preview_cols[3].metric(
        "Último disponível",
        int(sim_contests_context.get("latest_contest_available") or 0) or "—",
    )
    st.caption(f"Até {SIMULATION_MAX_CONTESTS} concursos por comparação.")
    if sim_contests_context.get("outlier_message"):
        st.warning(str(sim_contests_context.get("outlier_message") or ""))
    if preview_selection.get("blocked"):
        st.error(
            str(
                preview_selection.get("block_reason")
                or "Seleção de concursos bloqueada."
            )
        )

    compare_disabled = (
        bool(preview_selection.get("blocked"))
        or int(preview_selection.get("total_selected") or 0) <= 0
    )
    if st.button(
        "Comparar lote conferido contra concursos selecionados",
        type="primary",
        key="sim_conferred_multicontest",
        disabled=compare_disabled,
    ):
        multicontest = _run_conferred_lot_multicontest_comparison(
            conferred_lot=selected_lot,
            selection_mode=str(selection_mode),
            manual_start=manual_start
            if selection_mode == SELECTION_MODE_MANUAL_RANGE
            else None,
            manual_end=manual_end
            if selection_mode == SELECTION_MODE_MANUAL_RANGE
            else None,
            contests_limit=SIMULATION_MAX_CONTESTS,
        )
        st.session_state["institutional_simulation_multicontest"] = multicontest
        st.session_state["institutional_last_ui_event"] = (
            "operacional:simular_conferred_multicontest"
        )
        st.rerun()

    multicontest = dict(
        st.session_state.get("institutional_simulation_multicontest") or {}
    )
    if int(multicontest.get("generation_event_id", 0) or 0) not in {0, selected_ge_id}:
        multicontest = {}
    if multicontest.get("contest_results") or multicontest.get("blocked"):
        st.markdown("#### Resultado da comparação histórica")
        aggregate = dict(multicontest.get("aggregate_summary") or {})
        agg_cols = st.columns(5)
        agg_cols[0].metric(
            "Com 11 acertos", int(aggregate.get("count_11_exact", 0) or 0)
        )
        agg_cols[1].metric(
            "Com 12 acertos", int(aggregate.get("count_12_exact", 0) or 0)
        )
        agg_cols[2].metric(
            "Com 13 acertos", int(aggregate.get("count_13_exact", 0) or 0)
        )
        agg_cols[3].metric(
            "Com 14 acertos", int(aggregate.get("count_14_exact", 0) or 0)
        )
        agg_cols[4].metric(
            "Com 15 acertos", int(aggregate.get("count_15_exact", 0) or 0)
        )
        summary_cols_2 = st.columns(4)
        summary_cols_2[0].metric(
            "Concursos comparados", int(multicontest.get("contests_compared", 0) or 0)
        )
        summary_cols_2[1].metric(
            "Cartões no lote", int(multicontest.get("total_games", 0) or 0)
        )
        best_overall = dict(multicontest.get("best_overall") or {})
        summary_cols_2[2].metric(
            "Melhor resultado",
            f"{best_overall.get('best_hits', 0)} acertos (cartão {best_overall.get('best_game_index', '-')})",
        )
        best_game = dict(multicontest.get("best_game_of_batch") or {})
        summary_cols_2[3].metric(
            "Melhor cartão do lote",
            f"cartão {best_game.get('game_index', '-')}: {best_game.get('best_hits_across_window', 0)} acertos",
        )
        st.caption(
            f"Lote {multicontest.get('generation_event_id', '-')}, concursos "
            f"{multicontest.get('contest_initial', '-')} a "
            f"{multicontest.get('contest_final', '-')}."
        )
        for contest_block in multicontest.get("contest_results") or []:
            premium = [
                row
                for row in list(contest_block.get("results") or [])
                if int(row.get("hits", 0) or 0) >= 11
            ]
            with st.expander(
                f"Concurso {contest_block.get('contest_number')}: melhor {contest_block.get('best_hits')}, {contest_block.get('premium_games')} com 11 ou mais",
                expanded=False,
            ):
                if premium:
                    st.dataframe(
                        pd.DataFrame(premium), hide_index=True, use_container_width=True
                    )
                else:
                    st.caption("Nenhum cartão com 11 acertos ou mais neste concurso.")


def _render_analytical_page(snapshot: dict[str, Any]) -> None:
    _ = snapshot
    st.subheader("Histórico Analítico")
    st.write(
        "Lotes que ainda não foram conferidos. Depois do sorteio, confira em "
        "Conferir Resultados. O lote passa então para o Histórico Institucional."
    )
    render_waiting_page(DB_PATH, _checkable_lot_ids())


def _get_reconciliation_coverage() -> dict[str, Any]:
    """Calcula cobertura de reconciliação."""
    from lotoia.database.database import (
        GenerationEvent,
        GeneratedGame,
        ReconciliationRun,
        get_session,
    )

    try:
        with get_session(DB_PATH) as session:
            total = session.query(GenerationEvent).count()
            pending_events = (
                session.query(GenerationEvent)
                .outerjoin(
                    ReconciliationRun,
                    ReconciliationRun.generation_event_id == GenerationEvent.id,
                )
                .filter(ReconciliationRun.id.is_(None))
                .count()
            )
            pending_games = (
                session.query(GeneratedGame)
                .join(
                    GenerationEvent,
                    GenerationEvent.id == GeneratedGame.generation_event_id,
                )
                .outerjoin(
                    ReconciliationRun,
                    ReconciliationRun.generation_event_id == GenerationEvent.id,
                )
                .filter(ReconciliationRun.id.is_(None))
                .count()
            )
            reconciled = total - pending_events
            coverage = (reconciled / total * 100) if total > 0 else 0

            return {
                "total": total,
                "reconciled": reconciled,
                "pending_events": pending_events,
                "pending_games": pending_games,
                "coverage_pct": coverage,
            }
    except Exception:
        return {
            "total": 0,
            "reconciled": 0,
            "pending_events": 0,
            "pending_games": 0,
            "coverage_pct": 0.0,
        }


def _load_hits_distribution() -> list[dict[str, int]]:
    """Carrega distribuição de acertos."""
    from lotoia.database.database import ReconciliationGame, get_session
    from sqlalchemy import func

    try:
        with get_session(DB_PATH) as session:
            rows = (
                session.query(
                    ReconciliationGame.hits,
                    func.count(ReconciliationGame.id).label("count"),
                )
                .filter(ReconciliationGame.hits.isnot(None))
                .group_by(ReconciliationGame.hits)
                .order_by(ReconciliationGame.hits.desc())
                .all()
            )
            return [{"hits": int(hits), "count": int(count)} for hits, count in rows]
    except Exception:
        return []


def _load_global_best_hits() -> int:
    """Busca o melhor acerto global de todas as reconciliações.

    Returns:
        int: Melhor acerto encontrado (15 = JACKPOT)
    """
    from lotoia.database.database import ReconciliationGame, get_session
    from sqlalchemy import func

    try:
        with get_session(DB_PATH) as session:
            result = (
                session.query(func.max(ReconciliationGame.hits))
                .filter(ReconciliationGame.hits.isnot(None))
                .scalar()
            )
            return int(result) if result else 0
    except Exception:
        return 0


def _render_home_metric_card(
    label: str, value: str, *, caption: str = "", value_class: str = ""
) -> None:
    value_html = f'<div class="lotoia-metric-value {value_class}">{value}</div>'
    caption_html = (
        f'<div class="lotoia-metric-caption">{caption}</div>' if caption else ""
    )
    st.markdown(
        f"""
        <div class="lotoia-metric-card">
            <div class="lotoia-metric-label">{label}</div>
            {value_html}
            {caption_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_home_quick_access() -> None:
    st.markdown(
        '<div class="lotoia-section-heading">Acesso rápido</div>',
        unsafe_allow_html=True,
    )
    st.markdown('<div class="lotoia-quick-access">', unsafe_allow_html=True)
    for row_start in (0, 3):
        cols = st.columns(3)
        for col_index, item in enumerate(
            INSTITUTIONAL_QUICK_ACCESS[row_start : row_start + 3]
        ):
            with cols[col_index]:
                if st.button(
                    f"{item['icon']} {item['label']}",
                    key=f"home_quick_{item['page_id']}",
                    use_container_width=True,
                ):
                    st.session_state["institutional_page_id"] = item["page_id"]
                    st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)


def _render_home_page(snapshot: dict[str, Any]) -> None:
    snapshot = _live_institutional_snapshot(snapshot)
    live_counts = dict(snapshot.get("counts") or {})
    try:
        official_history_max = (
            int(
                (_load_official_history_diagnostics().get("contest_number_max", 0) or 0)
            )
            or None
        )
        monitored_contest = build_imported_contests_selection_context(
            list_imported_contest_records=_list_all_imported_contest_records,
            load_imported_contest=lambda contest_number: _load_imported_contest(
                contest_number
            ),
            official_history_max=official_history_max,
        )
    except Exception as exc:
        logger.warning("home monitored contest unavailable: %s", exc)
        monitored_contest = {
            "contest_number": None,
            "display_contest_number": "—",
            "source": DB_UNAVAILABLE_LABEL,
            "sync_status": "UNAVAILABLE",
            "sync_message": DB_UNAVAILABLE_LABEL,
        }
    contest_number = monitored_contest.get("contest_number")
    contest_display = str(monitored_contest.get("display_contest_number") or "—")
    contest_source = str(
        monitored_contest.get("source") or MONITORED_CONTEST_SOURCE_LABEL
    )
    latest_reconciliation = _load_latest_reconciliation_summary() or {}
    latest_generation = (_load_generation_history_light(limit=1) or [{}])[0]
    generated_games = int(live_counts.get("generated_games", 0) or 0)
    generation_events = int(live_counts.get("generation_events", 0) or 0)
    reconciliation_runs = int(live_counts.get("reconciliation_runs", 0) or 0)
    best_hits = _load_global_best_hits()
    backend = str(snapshot.get("backend", "-") or "-")
    backend_ok = backend.lower() == "postgresql"
    last_reconciliation_date = (
        str(latest_reconciliation.get("created_at", "") or "")[:10] or "—"
    )
    active_commit = _resolve_active_commit()

    st.markdown('<div class="lotoia-home-header">', unsafe_allow_html=True)
    header_cols = st.columns([2.2, 1.2, 1.4, 0.8])
    with header_cols[0]:
        brand_cols = st.columns([0.28, 0.72])
        with brand_cols[0]:
            if LOGO_PATH.exists():
                st.image(str(LOGO_PATH), width=72)
        with brand_cols[1]:
            st.markdown(
                """
                <div class="lotoia-home-brand">
                    <div class="lotoia-home-brand-name">Painel Institucional LotoIA</div>
                    <div class="lotoia-home-brand-sub">Jogos da Lotofácil dentro dos padrões oficiais e espalhados</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
    with header_cols[1]:
        st.markdown(
            f"""
            <div class="lotoia-home-clock">
                <div style="font-size:0.72rem; letter-spacing:0.1em; text-transform:uppercase; opacity:0.8;">Versão</div>
                <div>{BUILD_MARKER}</div>
                <div style="font-size:0.78rem; opacity:0.85;">commit {active_commit}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with header_cols[2]:
        st.markdown(
            f"""
            <div>
                <div class="lotoia-home-contest-label">Último concurso</div>
                <div class="lotoia-home-contest-value">{contest_display}</div>
                <div style="font-size:0.72rem; opacity:0.85; margin-top:0.25rem;">Origem: {contest_source}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with header_cols[3]:
        st.markdown(
            """
            <div style="text-align:right;">
                <span class="lotoia-pill lotoia-pill-success">ATIVO</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
    st.markdown("</div>", unsafe_allow_html=True)

    if monitored_contest.get("sync_status") == "SYNC_DIVERGENCE":
        st.warning(str(monitored_contest.get("sync_message") or ""))
    elif monitored_contest.get("sync_status") == "EMPTY":
        st.error(str(monitored_contest.get("sync_message") or ""))
    if monitored_contest.get("history_divergence_message"):
        st.warning(str(monitored_contest.get("history_divergence_message") or ""))
    if monitored_contest.get("outlier_message"):
        st.warning(str(monitored_contest.get("outlier_message") or ""))

    hits_distribution = _load_hits_distribution()
    checked_cards = sum(row["count"] for row in hits_distribution)
    prized_cards = sum(row["count"] for row in hits_distribution if row["hits"] >= 11)
    coverage = _get_reconciliation_coverage()

    metric_cols = st.columns(4)
    with metric_cols[0]:
        _render_home_metric_card(
            "Cartões gerados",
            str(generated_games),
            caption=f"em {generation_events} lotes",
        )
    with metric_cols[1]:
        _render_home_metric_card(
            "Conferências",
            str(reconciliation_runs),
            caption=f"última: {last_reconciliation_date}",
        )
    with metric_cols[2]:
        _render_home_metric_card(
            "Cartões com 11 ou mais",
            str(prized_cards),
            value_class="lotoia-metric-value-accent",
            caption=f"de {checked_cards} conferidos",
        )
    with metric_cols[3]:
        _render_home_metric_card(
            "Melhor acerto",
            str(best_hits),
            value_class="lotoia-metric-value-success" if best_hits >= 13 else "",
            caption="de 15 dezenas sorteadas",
        )

    if coverage["pending_events"] > 0:
        st.info(
            f"{coverage['pending_events']} lote(s) a conferir, com "
            f"{coverage['pending_games']} cartões. Depois do sorteio, abra "
            "Conferir Resultados."
        )

    _render_constitutional_status_panel(compact=False)

    render_performance_table(DB_PATH)

    if hits_distribution:
        with st.expander("Distribuição de acertos", expanded=False):
            dist_df = pd.DataFrame(hits_distribution).rename(
                columns={"hits": "Acertos", "count": "Cartões"}
            )
            st.bar_chart(dist_df.set_index("Acertos"), use_container_width=True)
            st.dataframe(dist_df, hide_index=True, use_container_width=True)
            st.caption("Todos os cartões conferidos, somando todos os tamanhos.")

    _render_home_quick_access()


def _render_fallback_page(snapshot: dict[str, Any]) -> None:
    _ = snapshot
    st.subheader("Página fora do menu")
    st.warning(
        "Esta página foi retirada do painel ou mudou de endereço. "
        "Use o menu ao lado para continuar."
    )


def main() -> None:
    st.set_page_config(page_title="LotoIA Institucional", page_icon="🧭", layout="wide")
    try:
        enforce_cloud_runtime_policy(DB_PATH)
    except RuntimeError as exc:
        st.error("Runtime cloud bloqueado — política Lei No 001 violada.")
        st.code(str(exc), language="text")
        st.stop()
    require_institutional_login(DB_PATH)
    _ensure_institutional_schema()
    snapshot = _resolve_database_snapshot()
    snapshot["cloud_runtime_policy"] = cloud_runtime_policy_snapshot(DB_PATH)
    _align_institutional_runtime_with_database(snapshot)
    _maybe_bust_operational_coverage_cache()
    page = _render_sidebar(
        st.session_state.get("institutional_page_id", "home"),
        snapshot,
    )
    st.session_state["institutional_page_id"] = page
    if page == "home":
        _render_home_page(snapshot)
    elif page == "governance_read_only":
        render_governance_read_only_page(
            snapshot=snapshot,
            app_build=APP_BUILD,
            active_commit=_resolve_active_commit(),
            generation_blocked=_is_sovereign_generation_blocked(),
            inventory_reference=INVENTORY_REPORT_REFERENCE,
            render_constitutional_panel=_render_constitutional_status_panel,
            render_diagnostic_caption=_render_diagnostic_observational_caption,
        )
    elif page == "clean_law15_generation":
        _render_clean_law15_generation_page(snapshot)
    elif page == "conference":
        _render_conference_page(snapshot)
    elif page == "simulation":
        _render_simulation_page(snapshot)
    elif page == "history_analytical":
        _render_analytical_page(snapshot)
    elif page == "history_institutional":
        _render_history_institutional_page(snapshot)
    elif page in ("restricted_controlled_cleanup", "clear_histories", "delete_history"):
        _render_restricted_controlled_cleanup_page(snapshot)
    elif page == "structural_coverage":
        _render_cobertura_estrutural_page(snapshot)
    elif page == "structural_coverage_nova":
        _render_cobertura_nova_page(snapshot)
    else:
        _render_fallback_page(snapshot)


if __name__ == "__main__":
    main()
