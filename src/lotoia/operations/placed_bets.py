"""Cartões que o dono já apostou na Caixa, marcados à mão no painel.

O painel não faz a aposta: ela é registrada e paga no app da Caixa.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from math import comb
from pathlib import Path

from sqlalchemy.exc import IntegrityError
from sqlalchemy.schema import CreateTable

from lotoia.combinatorics.expansion_engine import DEFAULT_STAKE_PRICE, SUPPORTED_EXPANDED_SIZES
from lotoia.database.database import DEFAULT_DATABASE_PATH, PlacedBet, get_engine, get_session
from lotoia.operations.lot_cards import load_lot_cards
from lotoia.statistics.prize_value import BET_SIZE

# A Caixa aceita de 15 a 20 dezenas por cartão.
MAX_BET_SIZE = SUPPORTED_EXPANDED_SIZES[-1]


class PlacedBetError(ValueError):
    """O cartão não pode ser marcado; a mensagem vai para a tela."""


def bet_cost(card_size: int) -> float | None:
    """Preço do cartão na Caixa; None quando ela não aceita o tamanho."""
    if not BET_SIZE <= card_size <= MAX_BET_SIZE:
        return None
    return round(comb(card_size, BET_SIZE) * DEFAULT_STAKE_PRICE, 2)


def ensure_placed_bets_table(db_path: Path = DEFAULT_DATABASE_PATH) -> None:
    with get_engine(db_path).begin() as connection:
        connection.execute(CreateTable(PlacedBet.__table__, if_not_exists=True))


def load_placed_bets(
    db_path: Path = DEFAULT_DATABASE_PATH, *, lot_ids: Sequence[int] | None = None
) -> dict[int, dict[int, float]]:
    """Por lote, o número de cada cartão apostado e quanto ele custou no dia."""
    with get_session(db_path) as session:
        rows = session.query(PlacedBet.generation_event_id, PlacedBet.card_number, PlacedBet.cost)
        if lot_ids is not None:
            rows = rows.filter(PlacedBet.generation_event_id.in_(lot_ids))
        bets: dict[int, dict[int, float]] = {}
        for lot_id, card, cost in rows.order_by(PlacedBet.card_number):
            bets.setdefault(lot_id, {})[card] = float(cost)
    return bets


def load_bet_times(
    db_path: Path = DEFAULT_DATABASE_PATH,
) -> dict[int, dict[int, tuple[float, datetime]]]:
    """Por lote e cartão apostado, quanto custou e quando foi marcado."""
    bets: dict[int, dict[int, tuple[float, datetime]]] = {}
    with get_session(db_path) as session:
        for row in session.query(PlacedBet).order_by(PlacedBet.card_number):
            at = row.placed_at
            at = at.replace(tzinfo=UTC) if at.tzinfo is None else at
            bets.setdefault(row.generation_event_id, {})[row.card_number] = (float(row.cost), at)
    return bets


def mark_bet(
    lot_id: int, card_number: int, *, placed: bool, db_path: Path = DEFAULT_DATABASE_PATH
) -> None:
    """Marca ou desmarca um cartão (contado a partir de 1). Repetir não muda nada."""
    found = load_lot_cards(db_path, lot_ids=[lot_id])
    if not found:
        raise PlacedBetError(f"O lote {lot_id} não existe.")
    [lot] = found
    if not 1 <= card_number <= len(lot.cards):
        raise PlacedBetError(f"O lote {lot_id} não tem o cartão {card_number}.")
    cost = bet_cost(len(lot.cards[card_number - 1]))
    if cost is None:
        raise PlacedBetError(f"A Caixa aceita até {MAX_BET_SIZE} dezenas por cartão.")
    with get_session(db_path) as session:
        saved = session.query(PlacedBet).filter_by(
            generation_event_id=lot_id, card_number=card_number
        )
        if not placed:
            saved.delete()
        elif saved.first() is None:
            session.add(PlacedBet(generation_event_id=lot_id, card_number=card_number, cost=cost))
        try:
            session.commit()
        except IntegrityError:
            session.rollback()  # Dois toques ao mesmo tempo: o outro já marcou.


def mark_whole_lot(lot_id: int, *, db_path: Path = DEFAULT_DATABASE_PATH) -> None:
    """Marca os cartões do lote que ainda não estavam marcados."""
    found = load_lot_cards(db_path, lot_ids=[lot_id])
    done = load_placed_bets(db_path, lot_ids=[lot_id]).get(lot_id, {})
    for card in range(1, len(found[0].cards) + 1 if found else 1):
        if card not in done:
            mark_bet(lot_id, card, placed=True, db_path=db_path)
