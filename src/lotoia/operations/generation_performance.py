"""Resultado das conferências por tamanho de cartão e por gerador (ADR 053)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import case, func

from lotoia.database.database import (
    DEFAULT_DATABASE_PATH,
    GenerationEvent,
    ReconciliationGame,
    get_session,
)
from lotoia.statistics.lot_report import PRIZE_HITS


@dataclass(frozen=True)
class GenerationPerformance:
    card_size: int
    spread: bool
    lots: int
    cards: int
    prized_cards: int
    best_hits: int
    mean_hits: float


def load_generation_performance(
    db_path: Any = DEFAULT_DATABASE_PATH,
) -> list[GenerationPerformance]:
    """Soma as conferências já gravadas. Não confere nem altera nada."""
    size = func.json_array_length(ReconciliationGame.numbers)
    spread = GenerationEvent.context_json["spread_generation"].as_string().isnot(None)
    with get_session(db_path) as session:
        rows = (
            session.query(
                size,
                spread,
                func.count(func.distinct(GenerationEvent.id)),
                func.count(ReconciliationGame.id),
                func.sum(case((ReconciliationGame.hits >= PRIZE_HITS, 1), else_=0)),
                func.max(ReconciliationGame.hits),
                func.avg(ReconciliationGame.hits),
            )
            .join(
                GenerationEvent,
                GenerationEvent.id == ReconciliationGame.generation_event_id,
            )
            .group_by(size, spread)
            .order_by(size, spread.desc())
            .all()
        )
    return [
        GenerationPerformance(
            card_size=int(row[0]),
            spread=bool(row[1]),
            lots=int(row[2]),
            cards=int(row[3]),
            prized_cards=int(row[4] or 0),
            best_hits=int(row[5] or 0),
            mean_hits=float(row[6] or 0),
        )
        for row in rows
    ]
