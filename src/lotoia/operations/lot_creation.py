"""Gera um lote do painel e grava no banco, sem depender da tela (ADR 054).

Grava as mesmas linhas que o painel em Streamlit, para os dois lerem os mesmos lotes.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from lotoia.clients.conference_utils import resolve_next_target_contest
from lotoia.database.contest_repository import ContestRepository
from lotoia.database.database import (
    DEFAULT_DATABASE_PATH,
    GeneratedGame,
    GenerationEvent,
    InstitutionalOutputSignature,
    get_session,
)
from lotoia.generation.spread_payload import build_spread_generation_payload
from lotoia.governance.batch_operational_scope import (
    OPERATIONAL_STATUS_NOT_OFFICIALIZED,
    OPERATIONAL_STATUS_OFFICIALIZED,
)
from lotoia.governance.lei15_core_002_sovereign import (
    is_generation_enabled,
    BATCH_LABEL,
)
from lotoia.governance.output_commander import (
    game_signature,
    load_all_output_signatures,
    output_commander_validate_games,
)
from lotoia.operations.contest_games import saved_cards
from lotoia.operations.lot_operational_status import build_lot_status_context
from lotoia.operations.operational_structural_memory import (
    compute_operational_structural_memory_snapshot,
    persist_operational_structural_memory,
)
from lotoia.statistics.official_pattern_memory import DRAW_SIZE, MAX_CARD_SIZE

logger = logging.getLogger(__name__)

MIN_CARDS, MAX_CARDS = 1, 100
CARD_SIZES = range(DRAW_SIZE, MAX_CARD_SIZE + 1)
PAST_TARGETS, FUTURE_TARGETS = 300, 10
BATCH_TYPE = "LEI15_CORE_002_SOVEREIGN"
SOURCE = "painel"
ROLES = {
    "generation_hierarchy": "LOTOIA_LAW_ONLY",
    "geometric_filters_role": "SAFETY_GUARDRAIL",
    "output_commander_role": "AUDITOR",
    "memory_registry_role": "REGISTRY",
}


class LotCreationError(ValueError):
    """O lote não pode ser gerado; a mensagem vai para a tela."""


@dataclass(frozen=True)
class CreatedLot:
    lot_id: int
    target_contest: int
    cards: tuple[tuple[int, ...], ...]
    repeated_removed: int


def _joined(numbers: Sequence[int]) -> str:
    return " ".join(f"{number:02d}" for number in numbers)


def resolve_target(requested: int | None, db_path: Path = DEFAULT_DATABASE_PATH) -> int:
    """Concurso do lote: o escolhido ou, sem escolha, o próximo."""
    upcoming = resolve_next_target_contest(db_path)
    if upcoming is None:
        raise LotCreationError("Nenhum resultado oficial no banco. Sincronize antes de gerar.")
    if requested is None:
        return upcoming
    latest = upcoming - 1
    first, last = max(1, latest - PAST_TARGETS), latest + FUTURE_TARGETS
    if not first <= requested <= last:
        raise LotCreationError(f"Escolha um concurso de {first} a {last}.")
    return requested


def _previous_contest_context(target: int, db_path: Path) -> dict[str, Any]:
    record = ContestRepository(db_path).get_official_history_contest(target - 1) or {}
    numbers = sorted(int(number) for number in record.get("dezenas") or [])
    found = len(numbers) == DRAW_SIZE
    return {
        "previous_contest_numbers": numbers if found else [],
        "rfe_previous_contest_found": found,
        "rfe_previous_contest_id": target - 1,
        "rfe_previous_contest_numbers": _joined(numbers) if found else "-",
        "rfe_previous_contest_message": ""
        if found
        else "Concurso anterior não encontrado na base oficial persistida.",
        "rfe_previous_contest_source": "official_lotofacil_history",
        "rfe_status": "OK" if found else "BLOQUEADO",
        "rfe_enabled": True,
    }


def _validate(games: Sequence[dict[str, Any]], *, quantity: int, size: int, batch_id: str, db_path: Path) -> None:
    """Quantidade, tamanho, dezenas e repetição dentro do lote."""
    finals = [{"numbers": game["final_card_numbers"]} for game in games]
    # O cartão tem de ser o núcleo de 15 mais as outras dezenas, sem sobra nem falta.
    split_ok = all(
        len(game["core_numbers"]) == DRAW_SIZE
        and sorted([*game["core_numbers"], *game["audited_reserve_numbers"]])
        == sorted(game["final_card_numbers"])
        for game in games
    )
    report = output_commander_validate_games(
        finals,
        batch_id=batch_id,
        target_size=size,
        required_total=quantity,
        db_path=db_path,
        historical_deduplication_mode="AUDIT_ONLY",
    )
    if not split_ok or report["status_comandante_saida"] != "APROVADO":
        logger.warning("LOT_VALIDATION_FAILED reason=%s", report["error_message"])
        raise LotCreationError("O lote não passou na validação e não foi gravado. Tente de novo.")


def _lot_context(
    payload: dict[str, Any], *, quantity: int, size: int, target: int, requested: int | None, batch_id: str, db_path: Path
) -> dict[str, Any]:
    first = payload["games"][0]
    now = datetime.now(UTC).isoformat()
    return {
        "source": SOURCE,
        "batch_id": batch_id,
        "target_contest": target,
        "user_target_contest": requested,
        "user_selected_target": requested is not None,
        "generation_mode": BATCH_TYPE,
        "analysis_batch_label": BATCH_LABEL,
        "analysis_batch_type": BATCH_TYPE,
        "multidezena_subordinate_core_002": size > DRAW_SIZE,
        "multidezena_not_lei15a": True,
        "sovereign_generation_path": "generate_best_games",
        "spread_generation": payload["spread_generation"],
        "selected_card_format": size,
        "card_format": size,
        "format_cartao": size,
        "format_label": f"{size} dezenas",
        "selected_quantity": quantity,
        "total_games": len(payload["games"]),
        "quantidade_nucleo": DRAW_SIZE,
        "nucleo_lei_15_size": DRAW_SIZE,
        "reservas_auditadas_count": size - DRAW_SIZE,
        "quantidade_reservas": size - DRAW_SIZE,
        "quantidade_final": size,
        "cartao_final_size": size,
        "fill_completed": True,
        "núcleo_lei_15": first["display_core_numbers"],
        "reservas_auditadas": first["display_audited_reserve_numbers"],
        "cartão_final": first["display_final_card_numbers"],
        "simulation_mode": False,
        "validation_flow": ["generated"],
        "structural_validation_completed": True,
        "structural_validation_at": now,
        "historical_deduplication_mode": "AUDIT_ONLY",
        **build_lot_status_context(),
        "operational_status": OPERATIONAL_STATUS_OFFICIALIZED,
        "officialization_status": OPERATIONAL_STATUS_NOT_OFFICIALIZED,
        "active_reading_scope": True,
        **_previous_contest_context(target, db_path),
        **ROLES,
    }


def _card_context(game: dict[str, Any], *, lot_id: int, index: int, signature: str) -> dict[str, Any]:
    size = game["card_format"]
    return {
        "game_index": index,
        "game_signature": signature,
        "source_generation_event_id": lot_id,
        "card_format": size,
        "selected_card_format": size,
        "format_cartao": size,
        "quantidade_nucleo": DRAW_SIZE,
        "quantidade_reservas": size - DRAW_SIZE,
        "quantidade_final": size,
        **{
            key: game[key]
            for key in (
                "core_numbers",
                "audited_reserve_numbers",
                "final_card_numbers",
                "display_core_numbers",
                "display_audited_reserve_numbers",
                "display_final_card_numbers",
            )
        },
    }


def _save_structural_memory(lot_id: int, games: list[dict[str, Any]], db_path: Path) -> None:
    """Leitura estrutural do lote; o lote já está gravado e não depende dela."""
    try:
        snapshot = compute_operational_structural_memory_snapshot(
            games, db_path=db_path, generation_event_id=lot_id
        )
        persist_operational_structural_memory(
            db_path, generation_event_id=lot_id, snapshot=snapshot
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("LOT_STRUCTURAL_MEMORY_FAILED lot=%s error=%s", lot_id, exc)


def create_lot(
    *,
    quantity: int,
    card_size: int,
    target_contest: int | None = None,
    seed: int | None = None,
    db_path: Path = DEFAULT_DATABASE_PATH,
) -> CreatedLot:
    """Gera os cartões dentro dos padrões oficiais e grava o lote."""
    if not is_generation_enabled():
        raise LotCreationError("A geração está desligada no servidor.")
    if not MIN_CARDS <= quantity <= MAX_CARDS:
        raise LotCreationError(f"Escolha de {MIN_CARDS} a {MAX_CARDS} cartões.")
    if card_size not in CARD_SIZES:
        raise LotCreationError(f"Escolha de {CARD_SIZES[0]} a {CARD_SIZES[-1]} dezenas.")

    started = time.monotonic()
    target = resolve_target(target_contest, db_path)
    seed = time.time_ns() % 1_000_000_000 if seed is None else seed
    batch_id = f"clean-law15-{seed}-{uuid.uuid4().hex[:8]}"
    payload = build_spread_generation_payload(
        requested_count=quantity, card_format=card_size, seed=seed, target_contest=target
    )
    _validate(payload["games"], quantity=quantity, size=card_size, batch_id=batch_id, db_path=db_path)
    context = _lot_context(
        payload,
        quantity=quantity,
        size=card_size,
        target=target,
        requested=target_contest,
        batch_id=batch_id,
        db_path=db_path,
    )
    # Até 15 dezenas o cartão é o núcleo; acima disso vale o cartão inteiro.
    games = [{**game, "numbers": game["final_card_numbers"]} for game in payload["games"]]
    # Os lotes pedidos pelo WhatsApp não têm assinatura registrada; vêm dos jogos gravados.
    known = load_all_output_signatures(db_path) | {game_signature(card) for card in saved_cards(target, db_path)}
    fresh = [game for game in games if game_signature(game["numbers"]) not in known]
    if not fresh:
        raise LotCreationError("Todos os cartões já tinham sido gerados antes. Tente de novo.")

    label = context["analysis_batch_label"]
    with get_session(db_path) as session:
        event = GenerationEvent(
            first_name="institutional",
            generated_games=games,
            context_json=context,
            ml_enabled=0,
            seed=seed,
            strategy="institutional_clean_hb",
            ranking_score=0.0,
            execution_time_ms=0.0,
            analysis_batch_label=label,
            analysis_batch_type=BATCH_TYPE,
        )
        session.add(event)
        session.flush()
        lot_id = int(event.id)
        signatures = []
        for index, game in enumerate(fresh, start=1):
            signature = game_signature(game["numbers"])
            signatures.append(signature)
            card = _card_context(game, lot_id=lot_id, index=index, signature=signature)
            session.add(
                GeneratedGame(
                    generation_event_id=lot_id,
                    target_contest=target,
                    origin="institutional",
                    generation_mode="hb_baseline",
                    game_index=index,
                    numbers=game["numbers"],
                    context_json={
                        "source": SOURCE,
                        "batch_id": batch_id,
                        "target_contest": target,
                        "analysis_batch_label": label,
                        **card,
                    },
                )
            )
            session.add(
                InstitutionalOutputSignature(
                    batch_id=batch_id,
                    generation_event_id=lot_id,
                    game_signature=signature,
                    payload={"source": SOURCE, "numbers": game["numbers"], **card},
                )
            )
        event.context_json = {
            **context,
            "total_games": len(fresh),
            "generation_event_id": lot_id,
            "game_signatures": signatures,
        }
        event.execution_time_ms = round((time.monotonic() - started) * 1000, 2)
        session.commit()

    if card_size == DRAW_SIZE:
        _save_structural_memory(lot_id, fresh, db_path)
    return CreatedLot(
        lot_id=lot_id,
        target_contest=target,
        cards=tuple(tuple(game["numbers"]) for game in fresh),
        repeated_removed=len(games) - len(fresh),
    )
