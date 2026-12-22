"""Leitura da classificação por jogo gravada nos lotes antigos — M-OPS-078.

Lotes novos não recebem classificação individual (ADR 053): valem inteiros. Aqui
só se lê o que já está gravado, para que os lotes antigos sigam visíveis.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from lotoia.operations.lot_operational_status import (
    is_analytical_history_eligible,
    is_official_conference_eligible,
)

MISSION_ID = "M-OPS-078"

GAME_QUALITY_ACCEPTABLE = "acceptable"


def resolve_game_quality_fields(
    game_context: Mapping[str, Any],
    *,
    parent_lot_context: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Classificação gravada no jogo; sem ela, vale a situação do lote."""
    context = dict(game_context or {})
    parent = dict(parent_lot_context or {})
    if context.get("game_quality_status"):
        return {
            "game_quality_status": str(context["game_quality_status"]),
            "game_quality_reason": str(context.get("game_quality_reason") or ""),
            "game_analytical_eligible": bool(context.get("game_analytical_eligible")),
            "game_conference_eligible": bool(context.get("game_conference_eligible")),
            "parent_lot_status": str(context.get("parent_lot_status") or ""),
        }
    return {
        "game_quality_status": GAME_QUALITY_ACCEPTABLE,
        "game_quality_reason": "lote_inteiro",
        "game_analytical_eligible": is_analytical_history_eligible(parent),
        "game_conference_eligible": is_official_conference_eligible(parent),
        "parent_lot_status": str(parent.get("lot_operational_status") or ""),
    }


def _select_games(
    generation: Mapping[str, Any],
    games: Sequence[Mapping[str, Any]],
    *,
    lot_is_eligible: Callable[[Mapping[str, Any]], bool],
    game_field: str,
) -> list[dict[str, Any]]:
    parent = dict(generation.get("context_json") or generation)
    game_list = [dict(game) for game in games]
    if lot_is_eligible(parent):
        return game_list
    if not parent.get("partial_promotion_enabled"):
        return []
    return [
        game
        for game in game_list
        if resolve_game_quality_fields(
            game.get("generation_context") or game.get("context_json") or {},
            parent_lot_context=parent,
        )[game_field]
    ]


def filter_analytical_games(
    generation: Mapping[str, Any],
    games: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Jogos do Histórico Analítico: o lote inteiro, se o lote estiver liberado."""
    return _select_games(
        generation,
        games,
        lot_is_eligible=is_analytical_history_eligible,
        game_field="game_analytical_eligible",
    )


def filter_conference_games(
    generation: Mapping[str, Any],
    games: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Jogos a conferir: o lote inteiro, se o lote estiver liberado (M-OPS-291)."""
    return _select_games(
        generation,
        games,
        lot_is_eligible=is_official_conference_eligible,
        game_field="game_conference_eligible",
    )
