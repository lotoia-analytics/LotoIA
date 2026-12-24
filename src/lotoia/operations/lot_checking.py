"""Confere um lote do painel com o resultado oficial, sem depender da tela (ADR 054)."""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from lotoia.database.contest_repository import ContestRepository
from lotoia.database.database import (
    DEFAULT_DATABASE_PATH,
    GeneratedGame,
    GenerationEvent,
    ReconciliationGame,
    ReconciliationRun,
    get_session,
)
from lotoia.operations.lot_cards import load_lot_cards, order_targets
from lotoia.operations.lot_operational_status import is_official_conference_eligible
from lotoia.operations.partial_game_promotion import filter_conference_games
from lotoia.statistics.hit_counts import decompose_hit_counts
from lotoia.statistics.lot_report import PRIZE_HITS
from lotoia.statistics.official_pattern_memory import DRAW_SIZE

logger = logging.getLogger(__name__)

CHECKED = "checked"
SOURCE = "institutional"
# Só os lotes mais novos entram na fila, como no painel em Streamlit.
QUEUE_LIMIT = 100


class LotCheckError(ValueError):
    """O lote não pode ser conferido; a mensagem vai para a tela."""


def _is_checked(context: Mapping[str, Any]) -> bool:
    return str(context.get("conference_status") or "").strip().lower() == CHECKED


def _is_released(context: Mapping[str, Any]) -> bool:
    return is_official_conference_eligible(context) or bool(
        int(context.get("games_promoted_to_conference") or 0)
    )


def checkable_lot_ids(db_path: Path = DEFAULT_DATABASE_PATH) -> set[int]:
    """Lotes gravados, liberados e ainda sem conferência."""
    with get_session(db_path) as session:
        newest = (
            session.query(GenerationEvent.id, GenerationEvent.context_json)
            .filter(
                session.query(GeneratedGame.id)
                .filter(GeneratedGame.generation_event_id == GenerationEvent.id)
                .exists()
            )
            .order_by(GenerationEvent.created_at.desc(), GenerationEvent.id.desc())
            .limit(QUEUE_LIMIT)
            .all()
        )
        done = {
            lot_id
            for (lot_id,) in session.query(ReconciliationRun.generation_event_id).filter(
                ReconciliationRun.generation_event_id.in_([row.id for row in newest])
            )
        }
    return {
        int(row.id)
        for row in newest
        if row.id not in done
        and not _is_checked(row.context_json or {})
        and _is_released(row.context_json or {})
    }


def _official_numbers(contest: int, db_path: Path) -> list[int]:
    repository = ContestRepository(db_path)
    record = (
        repository.get_contest(contest) or repository.get_official_history_contest(contest) or {}
    )
    numbers = sorted({int(number) for number in record.get("dezenas") or []})
    return numbers if len(numbers) == DRAW_SIZE else []


def _card_numbers(game: GeneratedGame) -> list[int]:
    context = game.context_json or {}
    return sorted(int(n) for n in context.get("final_card_numbers") or game.numbers)


def _save_check(
    session: Session, event: GenerationEvent, games: list[GeneratedGame], contest: int, drawn: list[int]
) -> None:
    cards = [_card_numbers(game) for game in games]
    hits = [len(set(card) & set(drawn)) for card in cards]
    prized = sum(value >= PRIZE_HITS for value in hits)
    totals = {"best_hits": max(hits), "total_hits": sum(hits), "prize_count": prized}
    run = ReconciliationRun(
        generation_event_id=event.id,
        contest_id=contest,
        source=SOURCE,
        status="reconciled",
        payload={"source": SOURCE, "contest_id": contest, **totals},
        **totals,
    )
    session.add(run)
    session.flush()
    for index, (game, card, value) in enumerate(zip(games, cards, hits, strict=True), start=1):
        won = value >= PRIZE_HITS
        session.add(
            ReconciliationGame(
                reconciliation_run_id=run.id,
                generation_event_id=event.id,
                contest_id=contest,
                game_index=index,
                numbers=card,
                hits=value,
                matched_numbers=sorted(set(card) & set(drawn)),
                prize_status="premiado" if won else "nao_premiado",
                prize_tier=f"faixa_{value}" if won else "",
                context_json={
                    "source": SOURCE,
                    "rank_original": int(game.game_index),
                    "missing_draw_numbers": sorted(set(drawn) - set(card)),
                    "extra_numbers": sorted(set(card) - set(drawn)),
                },
            )
        )
    counts = decompose_hit_counts(hits)
    event.context_json = {
        **(event.context_json or {}),
        "checked_at": datetime.now(UTC).isoformat(),
        "checked_against_contest": contest,
        "conference_status": CHECKED,
        "checked_result_summary": {
            **totals,
            "contest_number": contest,
            "games_count": len(hits),
            "hit_distribution": {str(k): v for k, v in Counter(hits).items()},
            **{f"count_{n}_exact": int(counts[f"count_{n}_exact"]) for n in range(11, 16)},
            "count_11_plus": int(counts["count_11_plus"]),
        },
    }


def check_lot(lot_id: int, db_path: Path = DEFAULT_DATABASE_PATH) -> int:
    """Confere o lote com o concurso dele e devolve o número do concurso."""
    with get_session(db_path) as session:
        # A trava impede que dois cliques gravem duas conferências.
        event = (
            session.query(GenerationEvent)
            .filter(GenerationEvent.id == lot_id)
            .with_for_update()
            .one_or_none()
        )
        games = (
            session.query(GeneratedGame)
            .filter(GeneratedGame.generation_event_id == lot_id)
            .order_by(GeneratedGame.game_index)
            .all()
        )
        if event is None or not games:
            raise LotCheckError(f"O lote {lot_id} não existe.")
        context = event.context_json or {}
        checked = _is_checked(context) or (
            session.query(ReconciliationRun.id)
            .filter(ReconciliationRun.generation_event_id == lot_id)
            .first()
        )
        if checked:
            raise LotCheckError(f"O lote {lot_id} já foi conferido.")
        if not filter_conference_games(
            {"context_json": context}, [{"context_json": game.context_json} for game in games]
        ):
            raise LotCheckError(f"O lote {lot_id} não está liberado para conferência.")
        target = max((int(game.target_contest or 0) for game in games), default=0)
        target = target or order_targets(session, [lot_id]).get(lot_id, 0)
        if not target:
            raise LotCheckError(f"O lote {lot_id} não tem concurso definido.")
        drawn = _official_numbers(target, db_path)
        if not drawn:
            raise LotCheckError(f"O concurso {target} ainda não tem resultado no banco.")
        _save_check(session, event, games, target, drawn)
        session.commit()
    return target


def check_ready_lots(db_path: Path = DEFAULT_DATABASE_PATH) -> list[int]:
    """Confere todo lote da fila cujo concurso já tem resultado. Devolve os lotes conferidos."""
    waiting = checkable_lot_ids(db_path)
    if not waiting:
        return []
    latest = ContestRepository(db_path).get_official_history_max_contest() or 0
    done = []
    for lot in reversed(load_lot_cards(db_path, lot_ids=sorted(waiting))):
        if not 0 < (lot.target_contest or 0) <= latest:
            continue
        try:
            check_lot(lot.lot_id, db_path)
        except LotCheckError as exc:  # Conferido por um clique nesse meio-tempo, por exemplo.
            logger.warning("LOT_AUTO_CHECK_SKIPPED lot=%s reason=%s", lot.lot_id, exc)
            continue
        except Exception as exc:  # noqa: BLE001 - um lote não pode impedir os outros
            logger.exception("LOT_AUTO_CHECK_ERROR lot=%s error=%s", lot.lot_id, exc)
            continue
        done.append(lot.lot_id)
    if done:
        logger.info("LOT_AUTO_CHECK lots=%s", done)
    return done
