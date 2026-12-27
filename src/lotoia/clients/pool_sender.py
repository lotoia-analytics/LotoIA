"""Envio das apostas e do resultado do bolão pelo WhatsApp.

O painel só grava o pedido: quem tem acesso ao WhatsApp é este serviço, que olha a fila a
cada meio minuto. O resultado sai sozinho depois da conferência do lote.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from lotoia.clients.evolution_client import EvolutionApiClient
from lotoia.clients.result_notifier import PRIZE_MIN_HITS, PRIZE_WAIT, SEND_PAUSE_SECONDS
from lotoia.database.contest_repository import ContestRepository
from lotoia.database.database import (
    DEFAULT_DATABASE_PATH,
    PoolMember,
    ReconciliationRun,
    get_session,
)
from lotoia.operations.contest_prizes import load_contest_prizes
from lotoia.operations.lot_cards import LotCards, LotCheck, load_latest_checks, load_lot_cards
from lotoia.operations.pools import (
    MAX_FAILURES,
    Member,
    PoolState,
    ensure_pool_tables,
    load_pools,
    member_share,
    quota_price,
)
from lotoia.operations.placed_bets import load_placed_bets
from lotoia.statistics.prize_value import card_prize, format_brl, total_prize

logger = logging.getLogger(__name__)

CHECK_SECONDS = 30
# Depois de uma falha, o WhatsApp pode estar fora do ar: espera mais antes de insistir.
RETRY_SECONDS = 600
BETS, RESULT = "bets", "result"


def _quotas(member: Member, pool: PoolState) -> str:
    return f"{member.quotas} de {pool.quotas}"


def _numbers(numbers: Sequence[int]) -> str:
    return " ".join(f"{number:02d}" for number in numbers)


def bets_text(pool: PoolState, member: Member, lot: LotCards, cost: float) -> str:
    count = "este é o cartão" if len(lot.cards) == 1 else f"estes são os {len(lot.cards)} cartões"
    paid = quota_price(cost, pool.quotas) * member.quotas
    return "\n".join(
        [
            f"🍀 *Bolão {pool.name}: apostas feitas!*",
            "",
            f"Oi, {member.name}! No concurso {lot.target_contest} da Lotofácil, {count}:",
            "",
            *(f"{index:02d}) {_numbers(card)}" for index, card in enumerate(lot.cards, start=1)),
            "",
            f"Suas cotas: *{_quotas(member, pool)}* ({format_brl(paid)})",
            "Quando sair o resultado, você recebe aqui os acertos e a sua parte. Boa sorte!",
        ]
    )


def pool_prize(lot: LotCards, check: LotCheck, db_path: Path) -> tuple[list[tuple[int, int]], float | None]:
    """Cartões premiados, como (cartão, acertos), e o prêmio somado; None se falta algum valor."""
    prizes = load_contest_prizes(db_path, contests=[check.contest])[check.contest]
    won = [(card, hits) for card, hits in enumerate(check.hits, start=1) if hits >= PRIZE_MIN_HITS]
    return won, total_prize(card_prize(lot.card_size, hits, prizes) for _, hits in won)


def result_text(
    pool: PoolState,
    member: Member,
    check: LotCheck,
    drawn: Sequence[int],
    won: Sequence[tuple[int, int]],
    prize: float | None,
) -> str:
    lines = [
        f"📊 *Bolão {pool.name}: saiu o resultado do concurso {check.contest}*",
        "",
        "Dezenas sorteadas:",
        _numbers(drawn),
        "",
    ]
    if not won:
        best = max(check.hits, default=0)
        lines.append(f"Oi, {member.name}! Nosso melhor cartão fez {best} acertos.")
        lines.append(f"O prêmio começa em {PRIZE_MIN_HITS}. Não foi dessa vez! 💪")
        return "\n".join(lines)
    count = "1 cartão premiado" if len(won) == 1 else f"{len(won)} cartões premiados"
    lines.append(f"🎉 Oi, {member.name}! Tivemos {count}:")
    lines.extend(f"Cartão {card:02d}: {hits} acertos 🏆" for card, hits in won)
    lines.append("")
    if prize is None:
        lines.append("💰 O valor do prêmio ainda não foi divulgado.")
        lines.append(f"Suas cotas: {_quotas(member, pool)}")
    else:
        lines.append(f"💰 Prêmio do bolão: {format_brl(prize)}")
        share = member_share(prize, member.quotas, pool.quotas)
        lines.append(f"*Sua parte: {format_brl(share)}* ({_quotas(member, pool)} cotas)")
    return "\n".join(lines)


def _claim(member_id: int, kind: str, db_path: Path) -> bool:
    """Reserva antes de enviar: duas cópias do serviço no ar não mandam a mesma mensagem."""
    sent = getattr(PoolMember, f"{kind}_sent_at")
    with get_session(db_path) as session:
        claimed = (
            session.query(PoolMember)
            .filter(PoolMember.id == member_id, sent.is_(None))
            .update({sent: datetime.now(UTC)}, synchronize_session=False)
        )
        session.commit()
    return claimed == 1


def _release(member_id: int, kind: str, db_path: Path) -> None:
    sent, failures = getattr(PoolMember, f"{kind}_sent_at"), getattr(PoolMember, f"{kind}_failures")
    with get_session(db_path) as session:
        session.query(PoolMember).filter(PoolMember.id == member_id).update(
            {sent: None, failures: failures + 1}, synchronize_session=False
        )
        session.commit()


def _due(pool: PoolState, kind: str) -> list[Member]:
    return [
        member
        for member in pool.members
        if not getattr(member, f"{kind}_sent") and getattr(member, f"{kind}_failures") < MAX_FAILURES
    ]


def _checked_lots(lot_ids: Sequence[int], db_path: Path) -> set[int]:
    with get_session(db_path) as session:
        rows = session.query(ReconciliationRun.generation_event_id).filter(
            ReconciliationRun.generation_event_id.in_(lot_ids)
        )
        return {int(lot_id) for (lot_id,) in rows}


def _writer(
    pool: PoolState, lot: LotCards, check: LotCheck | None, now: datetime, db_path: Path
) -> tuple[str, Callable[[Member], str]] | None:
    """O que o bolão tem para enviar agora; None enquanto o valor do prêmio não sai."""
    if check is None:
        cost = sum(load_placed_bets(db_path, lot_ids=[lot.lot_id]).get(lot.lot_id, {}).values())
        return BETS, lambda member: bets_text(pool, member, lot, cost)
    won, prize = pool_prize(lot, check, db_path)
    checked_at = check.checked_at
    checked_at = checked_at if checked_at.tzinfo else checked_at.replace(tzinfo=UTC)
    if won and prize is None and now - checked_at < PRIZE_WAIT:
        return None
    record = ContestRepository(db_path).get_official_history_contest(check.contest) or {}
    drawn = sorted(int(number) for number in record.get("dezenas") or [])
    return RESULT, lambda member: result_text(pool, member, check, drawn, won, prize)


def send_pool_messages(
    db_path: Path = DEFAULT_DATABASE_PATH,
    *,
    client: Any = None,
    now: datetime | None = None,
    pause: float = SEND_PAUSE_SECONDS,
) -> dict[str, int]:
    """Manda o que está na fila: as apostas antes do resultado, o resultado depois da conferência."""
    summary = {"sent": 0, "failed": 0}
    waiting = [
        pool
        for pool in load_pools(db_path)
        if pool.closed_at is not None and (_due(pool, BETS) or _due(pool, RESULT))
    ]
    checked = _checked_lots([pool.lot_id for pool in waiting], db_path) if waiting else set()
    waiting = [pool for pool in waiting if _due(pool, RESULT if pool.lot_id in checked else BETS)]
    if not waiting:
        return summary
    checks = load_latest_checks(db_path) if checked else {}
    lots = {lot.lot_id: lot for lot in load_lot_cards(db_path, lot_ids=[p.lot_id for p in waiting])}
    client = client or EvolutionApiClient()
    for pool in waiting:
        found = _writer(
            pool, lots[pool.lot_id], checks.get(pool.lot_id), now or datetime.now(UTC), db_path
        )
        if found is None:
            continue
        kind, write = found
        for member in _due(pool, kind):
            if not _claim(member.member_id, kind, db_path):
                continue
            if any(summary.values()):
                time.sleep(pause)
            if client.send_text(member.phone, write(member)):
                summary["sent"] += 1
            else:
                _release(member.member_id, kind, db_path)
                summary["failed"] += 1
    if any(summary.values()):
        logger.info("POOL_MESSAGES %s", summary)
    return summary


def start_pool_sender(
    stop: threading.Event, *, db_path: Path = DEFAULT_DATABASE_PATH
) -> threading.Thread | None:
    """Liga o envio em segundo plano. Só roda com PostgreSQL, a base oficial."""
    if ContestRepository(db_path).backend == "sqlite":
        return None

    def _loop() -> None:
        ready, wait = False, CHECK_SECONDS
        while True:
            try:
                if not ready:
                    ensure_pool_tables(db_path)
                    ready = True
                wait = RETRY_SECONDS if send_pool_messages(db_path)["failed"] else CHECK_SECONDS
            except Exception as exc:  # noqa: BLE001 - a rotina não pode parar
                logger.exception("POOL_SENDER_ERROR error=%s", exc)
                wait = RETRY_SECONDS
            if stop.wait(wait):
                return

    thread = threading.Thread(target=_loop, name="pool-sender", daemon=True)
    thread.start()
    return thread
