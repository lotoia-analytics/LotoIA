"""Cartões gravados de cada lote, para as leituras do painel (ADR 053)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from lotoia.database.database import (
    DEFAULT_DATABASE_PATH,
    GeneratedGame,
    GenerationEvent,
    LotoiaClientGeneration,
    ReconciliationGame,
    ReconciliationRun,
    get_session,
)


@dataclass(frozen=True)
class LotCards:
    lot_id: int
    created_at: datetime
    target_contest: int | None
    spread: bool
    cards: tuple[tuple[int, ...], ...]

    @property
    def card_size(self) -> int:
        return len(self.cards[0])


def order_targets(session: Session, lot_ids: Sequence[int]) -> dict[int, int]:
    """Concurso dos lotes pedidos por clientes, que fica gravado no pedido e não nos cartões."""
    rows = session.query(
        LotoiaClientGeneration.generation_event_id, LotoiaClientGeneration.concurso_alvo
    ).filter(
        LotoiaClientGeneration.generation_event_id.in_(lot_ids),
        LotoiaClientGeneration.concurso_alvo.isnot(None),
    )
    return {int(lot_id): int(contest) for lot_id, contest in rows}


def load_lot_cards(
    db_path: Any = DEFAULT_DATABASE_PATH, *, lot_ids: Sequence[int] | None = None
) -> list[LotCards]:
    """Lotes gravados, do mais novo ao mais antigo, com o cartão inteiro."""
    spread = GenerationEvent.context_json["spread_generation"].as_string().isnot(None)
    with get_session(db_path) as session:
        events = session.query(GenerationEvent.id, GenerationEvent.created_at, spread)
        games = session.query(
            GeneratedGame.generation_event_id,
            GeneratedGame.target_contest,
            GeneratedGame.numbers,
        )
        if lot_ids is not None:
            events = events.filter(GenerationEvent.id.in_(lot_ids))
            games = games.filter(GeneratedGame.generation_event_id.in_(lot_ids))
        cards: dict[int, list[tuple[int, ...]]] = {}
        targets: dict[int, int | None] = {}
        for lot_id, target, numbers in games.order_by(
            GeneratedGame.generation_event_id, GeneratedGame.game_index
        ):
            cards.setdefault(lot_id, []).append(
                tuple(sorted(int(number) for number in numbers))
            )
            targets[lot_id] = target
        ordered = order_targets(session, [key for key, target in targets.items() if not target])
        return [
            LotCards(
                lot_id=lot_id,
                created_at=created_at,
                target_contest=targets[lot_id] or ordered.get(lot_id),
                spread=bool(is_spread),
                cards=tuple(cards[lot_id]),
            )
            for lot_id, created_at, is_spread in events.order_by(
                GenerationEvent.id.desc()
            )
            if lot_id in cards
        ]


@dataclass(frozen=True)
class LotCheck:
    """Última conferência de um lote, com os acertos de cada cartão em ordem."""

    lot_id: int
    contest: int
    checked_at: datetime
    hits: tuple[int, ...]


def load_latest_checks(db_path: Any = DEFAULT_DATABASE_PATH) -> dict[int, LotCheck]:
    """A conferência mais recente de cada lote já conferido."""
    with get_session(db_path) as session:
        latest = (
            session.query(func.max(ReconciliationRun.id))
            .group_by(ReconciliationRun.generation_event_id)
            .scalar_subquery()
        )
        runs = {
            run_id: (lot_id, contest, checked_at)
            for run_id, lot_id, contest, checked_at in session.query(
                ReconciliationRun.id,
                ReconciliationRun.generation_event_id,
                ReconciliationRun.contest_id,
                ReconciliationRun.created_at,
            ).filter(ReconciliationRun.id.in_(latest))
        }
        hits: dict[int, list[int]] = {}
        for run_id, value in (
            session.query(
                ReconciliationGame.reconciliation_run_id, ReconciliationGame.hits
            )
            .filter(ReconciliationGame.reconciliation_run_id.in_(latest))
            .order_by(ReconciliationGame.game_index)
        ):
            hits.setdefault(run_id, []).append(int(value))
    return {
        lot_id: LotCheck(lot_id, contest, checked_at, tuple(hits.get(run_id, ())))
        for run_id, (lot_id, contest, checked_at) in runs.items()
    }
