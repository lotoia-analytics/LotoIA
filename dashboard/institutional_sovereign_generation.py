"""Estado da geração de jogos no painel (M-GER-044, ADR 053)."""

from __future__ import annotations

from lotoia.governance.lei15_core_002_sovereign import (
    BATCH_LABEL,
    ENV_GENERATION_ENABLED,
    is_generation_enabled,
)

MISSION_ID = "M-GER-044"

SOVEREIGN_GENERATION_STATUS_ACTIVE = "LIGADA"
SOVEREIGN_GENERATION_STATUS_BLOCKED = "BLOQUEADA"

ADM_GENERATOR_LABEL_ACTIVE = "Gerar jogos"
ADM_GENERATOR_LABEL_BLOCKED = "Gerar jogos — BLOQUEADO"

SOVEREIGN_GENERATION_DISCLAIMER = (
    "Cada lote sai dentro dos padrões aprendidos dos concursos oficiais, com os jogos "
    "espalhados para não repetirem as mesmas dezenas. Isso não é promessa de acerto."
)


def is_adm_sovereign_generation_active() -> bool:
    return is_generation_enabled()


def sovereign_generation_status_label() -> str:
    if is_adm_sovereign_generation_active():
        return SOVEREIGN_GENERATION_STATUS_ACTIVE
    return SOVEREIGN_GENERATION_STATUS_BLOCKED


def adm_generator_menu_label() -> str:
    if is_adm_sovereign_generation_active():
        return ADM_GENERATOR_LABEL_ACTIVE
    return ADM_GENERATOR_LABEL_BLOCKED


def build_sovereign_generation_activation_snapshot() -> dict[str, object]:
    active = is_adm_sovereign_generation_active()
    return {
        "mission_id": MISSION_ID,
        "core_id": "LEI15_CORE_002",
        "batch_label": BATCH_LABEL,
        "generation_active": active,
        "generation_status": sovereign_generation_status_label(),
        "env_var": ENV_GENERATION_ENABLED,
        "env_value_expected": "1" if active else "0",
        "generation_path": "generate_spread_batch",
        "persistence": "PostgreSQL — generation_events / generated_games",
    }
