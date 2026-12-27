"""Lotofácil Turbo, da Lotobanca: sorteios, lotes e conferência (ADR 055).

Fica em tabelas próprias, para nunca se misturar com os concursos, os lotes e os
prêmios da Caixa. Os sorteios chegam pela extensão do Chrome do dono, e os cartões são
gerados com os padrões deles (ADR 056).
"""

from __future__ import annotations

import logging
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import String, cast, func
from sqlalchemy.schema import CreateTable
from sqlalchemy.sql.elements import ColumnElement

from lotoia.database.database import (
    DEFAULT_DATABASE_PATH,
    TurboBet,
    TurboDraw,
    TurboLot,
    get_engine,
    get_session,
)
from lotoia.generation.spread_batch import generate_spread_batch
from lotoia.governance.lei15_core_002_sovereign import is_generation_enabled
from lotoia.models.draw import Draw as HistoryDraw
from lotoia.statistics.official_pattern_memory import (
    DRAW_SIZE,
    MIN_DRAWS,
    TOTAL_NUMBERS,
    learn_official_patterns,
)

logger = logging.getLogger(__name__)

# Tabela do site em 25/12/2026: quanto paga cada R$ 1 apostado. Só 15 acertos dão prêmio.
PRIZE_PER_REAL = {17: 5500.0, 18: 1100.0, 19: 495.0, 20: 115.5, 21: 33.0, 22: 9.9, 23: 3.3}
CARD_SIZES = tuple(PRIZE_PER_REAL)
PRIZE_HITS = DRAW_SIZE
MAX_CARDS = 100
MAX_DRAWS_PER_LOT = 24  # O limite da teimosinha no site.
DRAW_EVERY = timedelta(hours=1)
STAKES = (1, 2, 3, 4)  # Reais por cartão que o site aceita.


class TurboError(ValueError):
    """O pedido não pode ser atendido; a mensagem vai para a tela."""


@dataclass(frozen=True)
class Draw:
    number: int
    scheduled_at: datetime
    numbers: tuple[int, ...] = ()


@dataclass(frozen=True)
class Slot:
    """Horário de sorteio. `number` é None quando o site ainda não o publicou."""

    at: datetime
    number: int | None


@dataclass(frozen=True)
class Lot:
    lot_id: int
    created_at: datetime
    card_size: int
    cards: tuple[tuple[int, ...], ...]
    draw_times: tuple[datetime, ...]


@dataclass(frozen=True)
class Bet:
    stake: float
    placed_at: datetime


def _utc(moment: datetime) -> datetime:
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)


def ensure_turbo_tables(db_path: Path = DEFAULT_DATABASE_PATH) -> None:
    with get_engine(db_path).begin() as connection:
        for model in (TurboDraw, TurboLot, TurboBet):
            connection.execute(CreateTable(model.__table__, if_not_exists=True))


# --- Sorteios ------------------------------------------------------------------


def _validated(draw: Draw) -> Draw:
    numbers = tuple(sorted(draw.numbers))
    complete = len(numbers) == len(set(numbers)) == DRAW_SIZE
    if draw.number < 1 or (numbers and not complete):
        raise TurboError(f"O sorteio {draw.number} veio incompleto.")
    if any(not 1 <= number <= TOTAL_NUMBERS for number in numbers):
        raise TurboError(f"O sorteio {draw.number} tem dezena fora de 01 a 25.")
    if draw.scheduled_at.tzinfo is None:
        raise TurboError(f"O sorteio {draw.number} veio sem fuso horário.")
    return Draw(draw.number, _utc(draw.scheduled_at), numbers)


def save_draws(draws: Sequence[Draw], db_path: Path = DEFAULT_DATABASE_PATH) -> int:
    """Grava os sorteios lidos no site e devolve quantos resultados são novos.

    Um resultado gravado não muda: ele já pode ter sido usado numa conferência.
    """
    received = {draw.number: draw for draw in map(_validated, draws)}
    new = 0
    with get_session(db_path) as session:
        saved = {
            row.number: row
            for row in session.query(TurboDraw).filter(TurboDraw.number.in_(received))
        }
        for number, draw in received.items():
            row = saved.get(number)
            if row is None:
                row = TurboDraw(number=number, scheduled_at=draw.scheduled_at, numbers=[])
                session.add(row)
            if row.numbers:
                if draw.numbers and list(draw.numbers) != row.numbers:
                    logger.warning("TURBO_RESULT_CHANGED draw=%s", number)
                continue
            row.scheduled_at = draw.scheduled_at
            if draw.numbers:
                row.numbers = list(draw.numbers)
                new += 1
        session.commit()
    return new


def _draw(row: TurboDraw) -> Draw:
    return Draw(row.number, _utc(row.scheduled_at), tuple(row.numbers))


def _has_result() -> ColumnElement[bool]:
    return cast(TurboDraw.numbers, String) != "[]"


def results_version(db_path: Path = DEFAULT_DATABASE_PATH) -> tuple[int, int]:
    """Quantos resultados há e o número do último; muda quando entra um novo."""
    with get_session(db_path) as session:
        count, last = (
            session.query(func.count(TurboDraw.number), func.max(TurboDraw.number))
            .filter(_has_result())
            .one()
        )
    return int(count), int(last or 0)


def load_results(
    db_path: Path = DEFAULT_DATABASE_PATH,
    *,
    limit: int | None = None,
    since: datetime | None = None,
) -> list[Draw]:
    """Sorteios já realizados, do mais novo ao mais antigo."""
    with get_session(db_path) as session:
        rows = session.query(TurboDraw).filter(_has_result())
        if since is not None:
            rows = rows.filter(TurboDraw.scheduled_at >= _utc(since))
        return [_draw(row) for row in rows.order_by(TurboDraw.number.desc()).limit(limit)]


def _future(now: datetime, db_path: Path) -> list[Slot]:
    with get_session(db_path) as session:
        rows = session.query(TurboDraw).filter(TurboDraw.scheduled_at > now)
        return [
            Slot(_utc(row.scheduled_at), row.number)
            for row in rows.order_by(TurboDraw.scheduled_at)
        ]


def next_slots(
    count: int, *, now: datetime | None = None, db_path: Path = DEFAULT_DATABASE_PATH
) -> list[Slot]:
    """Próximos horários de sorteio, que ficam abertos no site até a hora do sorteio.

    Usa os que o site publicou e completa de hora em hora, que é o ritmo dele.
    """
    now = _utc(now or datetime.now(UTC))
    slots = _future(now, db_path)
    last = slots[-1].at if slots else now.replace(minute=0, second=0, microsecond=0)
    slots += [Slot(last + DRAW_EVERY * step, None) for step in range(1, count + 1)]
    return slots[:count]


# --- Lotes ---------------------------------------------------------------------


def create_lot(
    *,
    quantity: int,
    card_size: int,
    draws: int = 1,
    first: datetime | None = None,
    seed: int | None = None,
    now: datetime | None = None,
    db_path: Path = DEFAULT_DATABASE_PATH,
) -> int:
    """Gera os cartões com o gerador da ADR 052 e grava o lote. Devolve o número dele."""
    if not is_generation_enabled():
        raise TurboError("A geração está desligada no servidor.")
    if not 1 <= quantity <= MAX_CARDS:
        raise TurboError(f"Escolha de 1 a {MAX_CARDS} cartões.")
    if card_size not in PRIZE_PER_REAL:
        raise TurboError(f"A Lotofácil Turbo aceita de {CARD_SIZES[0]} a {CARD_SIZES[-1]} dezenas.")
    if not 1 <= draws <= MAX_DRAWS_PER_LOT:
        raise TurboError(f"Escolha de 1 a {MAX_DRAWS_PER_LOT} sorteios.")

    slots = next_slots(2 * MAX_DRAWS_PER_LOT, now=now, db_path=db_path)
    if first is not None:
        slots = [slot for slot in slots if slot.at >= _utc(first)]
        if not slots or slots[0].at != _utc(first):
            raise TurboError("Esse horário já passou. Escolha outro.")
    if len(slots) < draws:
        raise TurboError("Escolha um horário mais próximo.")

    history = load_results(db_path)
    if len(history) < MIN_DRAWS:
        raise TurboError(
            f"Faltam resultados da Lotofácil Turbo: há {len(history)} e são precisos {MIN_DRAWS}. "
            "Abra a página ao vivo no Chrome com a extensão."
        )
    memory = learn_official_patterns(
        [HistoryDraw(contest=draw.number, numbers=list(draw.numbers)) for draw in history]
    )
    seed = time.time_ns() % 1_000_000_000 if seed is None else seed
    batch = generate_spread_batch(memory, count=quantity, card_size=card_size, seed=seed)
    with get_session(db_path) as session:
        lot = TurboLot(
            card_size=card_size,
            cards=[list(card.numbers) for card in batch.cards],
            draw_times=[slot.at.isoformat() for slot in slots[:draws]],
            seed=seed,
        )
        session.add(lot)
        session.commit()
        return int(lot.id)


def load_lots(
    db_path: Path = DEFAULT_DATABASE_PATH, *, lot_id: int | None = None
) -> list[Lot]:
    """Lotes da Lotofácil Turbo, do mais novo ao mais antigo."""
    with get_session(db_path) as session:
        rows = session.query(TurboLot).order_by(TurboLot.id.desc())
        if lot_id is not None:
            rows = rows.filter(TurboLot.id == lot_id)
        return [
            Lot(
                lot_id=row.id,
                created_at=_utc(row.created_at),
                card_size=row.card_size,
                cards=tuple(tuple(card) for card in row.cards),
                draw_times=tuple(datetime.fromisoformat(text) for text in row.draw_times),
            )
            for row in rows
        ]


def check_lot(lot: Lot, results: Mapping[datetime, Draw]) -> list[tuple[datetime, Draw | None, list[int]]]:
    """Por horário do lote: o sorteio, se já saiu, e os acertos de cada cartão."""
    checked = []
    for at in lot.draw_times:
        draw = results.get(at)
        hits = [len(set(card) & set(draw.numbers)) for card in lot.cards] if draw else []
        checked.append((at, draw, hits))
    return checked


# --- Apostas -------------------------------------------------------------------


def load_turbo_bets(db_path: Path = DEFAULT_DATABASE_PATH) -> dict[int, Bet]:
    """Lotes marcados como apostados na Lotobanca, com o valor por cartão."""
    with get_session(db_path) as session:
        return {
            row.lot_id: Bet(float(row.stake), _utc(row.placed_at))
            for row in session.query(TurboBet)
        }


def mark_turbo_bet(
    lot_id: int, stake: int | None, *, db_path: Path = DEFAULT_DATABASE_PATH
) -> None:
    """Anota o lote inteiro como apostado, a `stake` reais por cartão; None desfaz.

    O painel não faz a aposta: ela é registrada e paga na Lotobanca.
    """
    if not load_lots(db_path, lot_id=lot_id):
        raise TurboError(f"O lote {lot_id} da Lotofácil Turbo não existe.")
    if stake is not None and stake not in STAKES:
        raise TurboError(f"A aposta vai de R$ {STAKES[0]} a R$ {STAKES[-1]} por cartão.")
    with get_session(db_path) as session:
        saved = session.get(TurboBet, lot_id)
        if stake is None:
            if saved is not None:
                session.delete(saved)
        elif saved is None:
            session.add(TurboBet(lot_id=lot_id, stake=stake))
        else:
            saved.stake = stake
        session.commit()
