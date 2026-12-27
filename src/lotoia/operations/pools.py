"""Bolões entre conhecidos do dono: cotas, participantes e a parte de cada um.

O dono registra as apostas no app da Caixa, no próprio nome, e acerta o dinheiro com o grupo. Ele anota quem entrou e quem pagou, e o
serviço do WhatsApp envia as apostas e o resultado (`lotoia.clients.pool_sender`).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from math import floor
from pathlib import Path

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateTable

from lotoia.clients.draw_schedule import next_contest
from lotoia.clients.phone_utils import mobile_with_ninth_digit, phone_lookup_candidates
from lotoia.database.contest_repository import ContestRepository
from lotoia.database.database import (
    DEFAULT_DATABASE_PATH,
    Pool,
    PoolMember,
    get_engine,
    get_session,
)
from lotoia.operations.lot_cards import LotCards, load_lot_cards
from lotoia.operations.placed_bets import bet_cost, load_placed_bets

MAX_QUOTAS = 100
MAX_NAME = 60
# O serviço insiste sozinho até aqui; depois, só quando o dono mandar tentar de novo.
MAX_FAILURES = 5


class PoolError(ValueError):
    """O pedido não pode ser atendido; a mensagem vai para a tela."""


@dataclass(frozen=True)
class Member:
    member_id: int
    name: str
    phone: str
    quotas: int
    paid: bool
    bets_sent: bool
    bets_failures: int
    result_sent: bool
    result_failures: int


@dataclass(frozen=True)
class PoolState:
    pool_id: int
    name: str
    lot_id: int
    quotas: int
    min_quotas: int
    closed_at: datetime | None
    # Números dos cartões registrados e o custo deles; None enquanto o bolão não fecha.
    cards: tuple[int, ...] | None
    cost: float | None
    members: tuple[Member, ...]

    @property
    def taken(self) -> int:
        return sum(member.quotas for member in self.members)


def quota_price(cost: float, quotas: int) -> float:
    """Preço da cota, arredondado para cima no centavo: o bolão nunca fica devendo."""
    return -(-round(cost * 100) // quotas) / 100


def member_share(prize: float, quotas: int, total: int) -> float:
    """Parte do prêmio de quem tem `quotas` cotas, arredondada para baixo no centavo."""
    return floor(round(prize * 100) * quotas / total) / 100


def ensure_pool_tables(db_path: Path = DEFAULT_DATABASE_PATH) -> None:
    with get_engine(db_path).begin() as connection:
        for table in (Pool, PoolMember):
            connection.execute(CreateTable(table.__table__, if_not_exists=True))


def _member(row: PoolMember) -> Member:
    return Member(
        member_id=row.id,
        name=row.name,
        phone=row.phone,
        quotas=row.quotas,
        paid=row.paid,
        bets_sent=row.bets_sent_at is not None,
        bets_failures=row.bets_failures,
        result_sent=row.result_sent_at is not None,
        result_failures=row.result_failures,
    )


def load_pools(
    db_path: Path = DEFAULT_DATABASE_PATH, *, pool_ids: Sequence[int] | None = None
) -> list[PoolState]:
    """Bolões do mais novo ao mais antigo, com os participantes na ordem em que entraram."""
    with get_session(db_path) as session:
        pools = session.query(Pool).order_by(Pool.id.desc())
        members = session.query(PoolMember).order_by(PoolMember.id)
        if pool_ids is not None:
            pools = pools.filter(Pool.id.in_(pool_ids))
            members = members.filter(PoolMember.pool_id.in_(pool_ids))
        grouped: dict[int, list[Member]] = {}
        for row in members:
            grouped.setdefault(row.pool_id, []).append(_member(row))
        return [
            PoolState(
                pool_id=row.id,
                name=row.name,
                lot_id=row.generation_event_id,
                quotas=row.quotas,
                min_quotas=row.min_quotas,
                closed_at=row.closed_at,
                cards=tuple(row.cards) if row.cards is not None else None,
                cost=row.cost,
                members=tuple(grouped.get(row.id, ())),
            )
            for row in pools
        ]


def pooled_lots(db_path: Path = DEFAULT_DATABASE_PATH) -> set[int]:
    with get_session(db_path) as session:
        return {lot_id for (lot_id,) in session.query(Pool.generation_event_id)}


def is_pool_member(phone: str, db_path: Path = DEFAULT_DATABASE_PATH) -> bool:
    try:
        candidates = phone_lookup_candidates(phone)
    except ValueError:
        return False
    with get_session(db_path) as session:
        found = (
            session.query(PoolMember.id)
            .join(Pool, Pool.id == PoolMember.pool_id)
            .filter(PoolMember.phone.in_(candidates), Pool.closed_at.isnot(None))
            .first()
        )
    return found is not None


def _latest_contest(db_path: Path) -> int:
    return int(ContestRepository(db_path).get_official_history_max_contest() or 0)


def _was_drawn(lot: LotCards, db_path: Path) -> bool:
    """O sorteio já aconteceu, mesmo que o resultado ainda não tenha entrado no banco."""
    contest, draw = next_contest(db_path)
    return contest == lot.target_contest and draw is not None and datetime.now(UTC) >= draw


def open_lots(db_path: Path = DEFAULT_DATABASE_PATH) -> list[LotCards]:
    """Lotes que ainda podem virar bolão: concurso sem resultado, tamanho aceito e sem outro bolão."""
    latest, used = _latest_contest(db_path), pooled_lots(db_path)
    return [
        lot
        for lot in load_lot_cards(db_path)
        if (lot.target_contest or 0) > latest
        and bet_cost(lot.card_size) is not None
        and lot.lot_id not in used
    ]


def _clean_name(name: str, missing: str) -> str:
    cleaned = " ".join(name.split())
    if not cleaned:
        raise PoolError(missing)
    if len(cleaned) > MAX_NAME:
        raise PoolError(f"O nome pode ter até {MAX_NAME} letras.")
    return cleaned


def clean_phone(phone: str) -> str:
    """Celular brasileiro com DDD, no formato que o WhatsApp usa."""
    digits = re.sub(r"\D", "", phone).lstrip("0")
    # Sem o 55 do país, são o DDD e o número; 55 também é o DDD de Santa Maria (RS).
    number = mobile_with_ninth_digit(f"55{digits}" if len(digits) in (10, 11) else digits)
    # 55, DDD sem zero e nove dígitos que começam com 9.
    if not (len(number) == 13 and number.startswith("55") and "0" not in number[2:4] and number[4] == "9"):
        raise PoolError("Confira o WhatsApp: DDD e número, como 65 99999-0000.")
    return number


def _pool(session: Session, pool_id: int) -> Pool:
    # A trava impede que duas abas passem do total de cotas.
    pool = session.query(Pool).filter(Pool.id == pool_id).with_for_update().one_or_none()
    if pool is None:
        raise PoolError("Esse bolão não existe mais.")
    return pool


def _open_pool(session: Session, pool_id: int) -> Pool:
    pool = _pool(session, pool_id)
    if pool.closed_at is not None:
        raise PoolError("As apostas já foram enviadas. As cotas deste bolão não mudam mais.")
    return pool


def _pool_member(session: Session, pool_id: int, member_id: int) -> PoolMember:
    row = session.query(PoolMember).filter_by(id=member_id, pool_id=pool_id).one_or_none()
    if row is None:
        raise PoolError("Esse participante não está mais no bolão.")
    return row


def _check_room(session: Session, pool: Pool, quotas: int, *, besides: int | None = None) -> None:
    taken = sum(
        row.quotas
        for row in session.query(PoolMember).filter_by(pool_id=pool.id)
        if row.id != besides
    )
    free = pool.quotas - taken
    if quotas < 1:
        raise PoolError("Cada participante precisa de pelo menos 1 cota.")
    if quotas > free:
        raise PoolError("Não há cotas livres." if free < 1 else f"Cotas livres: {free}.")


def _commit_member(session: Session) -> None:
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise PoolError("Esse WhatsApp já está neste bolão.") from None


def create_pool(
    *, name: str, lot_id: int, quotas: int, min_quotas: int, db_path: Path = DEFAULT_DATABASE_PATH
) -> int:
    # A tela e a mensagem já dizem "Bolão" antes do nome.
    name = _clean_name(re.sub(r"^\s*bol[aã]o\s+", "", name, flags=re.IGNORECASE), "Dê um nome ao bolão.")
    if not 1 <= quotas <= MAX_QUOTAS:
        raise PoolError(f"O bolão pode ter de 1 a {MAX_QUOTAS} cotas.")
    if not 1 <= min_quotas <= quotas:
        raise PoolError(f"O mínimo vai de 1 até as {quotas} cotas do bolão.")
    if lot_id not in {lot.lot_id for lot in open_lots(db_path)}:
        raise PoolError(f"O lote {lot_id} não pode virar bolão: já saiu, já tem um ou não existe.")
    with get_session(db_path) as session:
        pool = Pool(name=name, generation_event_id=lot_id, quotas=quotas, min_quotas=min_quotas)
        session.add(pool)
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            raise PoolError(f"O lote {lot_id} já tem um bolão.") from None
        return pool.id


def delete_pool(pool_id: int, *, db_path: Path = DEFAULT_DATABASE_PATH) -> None:
    """Só antes do envio: depois, o grupo já conta com o bolão."""
    with get_session(db_path) as session:
        pool = _open_pool(session, pool_id)
        session.query(PoolMember).filter_by(pool_id=pool_id).delete()
        session.delete(pool)
        session.commit()


def add_member(
    pool_id: int, *, name: str, phone: str, quotas: int, db_path: Path = DEFAULT_DATABASE_PATH
) -> None:
    name, phone = _clean_name(name, "Escreva o nome do participante."), clean_phone(phone)
    with get_session(db_path) as session:
        _check_room(session, _open_pool(session, pool_id), quotas)
        session.add(PoolMember(pool_id=pool_id, name=name, phone=phone, quotas=quotas))
        _commit_member(session)


def update_member(
    pool_id: int,
    member_id: int,
    *,
    name: str,
    phone: str,
    quotas: int,
    db_path: Path = DEFAULT_DATABASE_PATH,
) -> None:
    """Trocar o número depois do envio manda as mensagens de novo, agora para o número certo."""
    name, phone = _clean_name(name, "Escreva o nome do participante."), clean_phone(phone)
    with get_session(db_path) as session:
        _pool(session, pool_id)
        row = _pool_member(session, pool_id, member_id)
        if quotas != row.quotas:
            _check_room(session, _open_pool(session, pool_id), quotas, besides=member_id)
        if phone != row.phone:
            row.bets_sent_at = row.result_sent_at = None
            row.bets_failures = row.result_failures = 0
        row.name, row.phone, row.quotas = name, phone, quotas
        _commit_member(session)


def set_paid(
    pool_id: int, member_id: int, *, paid: bool, db_path: Path = DEFAULT_DATABASE_PATH
) -> None:
    with get_session(db_path) as session:
        _pool_member(session, pool_id, member_id).paid = paid
        session.commit()


def remove_member(pool_id: int, member_id: int, *, db_path: Path = DEFAULT_DATABASE_PATH) -> None:
    with get_session(db_path) as session:
        _open_pool(session, pool_id)
        session.delete(_pool_member(session, pool_id, member_id))
        session.commit()


def close_pool(pool_id: int, *, db_path: Path = DEFAULT_DATABASE_PATH) -> None:
    """Fecha as cotas e põe na fila de envio só os cartões marcados como registrados.

    As cotas sem dono ficam com o organizador: o preço e a parte dos outros não mudam.
    """
    with get_session(db_path) as session:
        pool = _open_pool(session, pool_id)
        taken = sum(row.quotas for row in session.query(PoolMember).filter_by(pool_id=pool_id))
        if taken < pool.min_quotas:
            raise PoolError(f"O mínimo é de {pool.min_quotas} cotas com dono, e há {taken}.")
        [lot] = load_lot_cards(db_path, lot_ids=[pool.generation_event_id])
        if (lot.target_contest or 0) <= _latest_contest(db_path) or _was_drawn(lot, db_path):
            raise PoolError(f"O concurso {lot.target_contest} já foi sorteado.")
        placed = load_placed_bets(db_path, lot_ids=[lot.lot_id]).get(lot.lot_id, {})
        if not placed:
            raise PoolError("Marque os cartões que você registrou no app da Caixa.")
        pool.cards, pool.cost = sorted(placed), round(sum(placed.values()), 2)
        pool.closed_at = datetime.now(UTC)
        session.commit()


def retry_failed(pool_id: int, *, db_path: Path = DEFAULT_DATABASE_PATH) -> None:
    """Zera a contagem de falhas, para o serviço tentar de novo quem não recebeu."""
    with get_session(db_path) as session:
        for row in session.query(PoolMember).filter_by(pool_id=pool_id):
            row.bets_failures = row.result_failures = 0
        session.commit()
