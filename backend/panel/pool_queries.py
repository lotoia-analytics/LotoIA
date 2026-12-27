"""Leituras da tela Bolões."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

from backend.panel import queries
from lotoia.clients.pool_sender import bets_text, pool_prize, registered_hits, result_text
from lotoia.database.database import LotofacilOfficialHistory, get_session
from lotoia.operations.lot_cards import LotCards, LotCheck, load_latest_checks, load_lot_cards
from lotoia.operations.placed_bets import bet_cost, load_placed_bets
from lotoia.operations.pools import (
    MAX_FAILURES,
    MAX_QUOTAS,
    Member,
    PoolState,
    load_pools,
    member_share,
    open_lots,
    quota_price,
)


def _cost(lot: LotCards, placed: Mapping[int, float]) -> float:
    """Custo do lote inteiro: o que já foi apostado, pelo preço do dia; o resto, pelo de hoje."""
    price = bet_cost(lot.card_size) or 0
    return round(sum(placed.get(card, price) for card in range(1, len(lot.cards) + 1)), 2)


def _registered(pool: PoolState, lot: LotCards) -> Sequence[int]:
    return range(1, len(lot.cards) + 1) if pool.cards is None else pool.cards


def _next_draw() -> dict[str, Any]:
    """Data e prêmio estimado do próximo concurso, como a Caixa publicou no último resultado."""
    upcoming = queries.next_draw()
    contest = upcoming["contest"]
    with get_session(queries.DB) as session:
        latest = session.get(LotofacilOfficialHistory, contest - 1) if contest else None
        text = latest.metadata_json if latest else None
    try:
        metadata = json.loads(text or "{}")
        estimate = float(metadata.get("valorEstimadoProximoConcurso") or 0)
    except (AttributeError, TypeError, ValueError):
        estimate = 0
    return {"contest": contest, "at": upcoming["draw_at"], "estimate": estimate or None}


def _history(pools: Sequence[PoolState], rows: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Por pessoa, quanto gastou e quanto voltou nos bolões já enviados."""
    people: dict[str, dict[str, Any]] = {}

    def add(key: str, name: str, quotas: int, row: dict[str, Any]) -> None:
        person = people.setdefault(
            key, {"name": name, "pools": 0, "spent": 0.0, "back": 0.0, "waiting": 0, "unknown": 0}
        )
        person["pools"] += 1
        person["spent"] = round(person["spent"] + row["price"] * quotas, 2)
        if not row["checked"]:
            person["waiting"] += 1
        elif row["prize"] is None:
            person["unknown"] += 1
        else:
            share = member_share(row["prize"], quotas, row["quotas"])
            person["back"] = round(person["back"] + share, 2)

    for pool, row in zip(pools, rows, strict=True):
        if pool.closed_at is None:
            continue
        for member in pool.members:
            add(member.phone, member.name, member.quotas, row)
        if pool.taken < pool.quotas:
            add("", "Cotas livres, suas", pool.quotas - pool.taken, row)
    return sorted(people.values(), key=lambda person: person["name"].casefold())


def _summary(
    pool: PoolState, lot: LotCards, check: LotCheck | None, placed: Mapping[int, float]
) -> dict[str, Any]:
    # Antes de fechar, a conta é do lote inteiro; depois, só dos cartões registrados.
    registered = _registered(pool, lot)
    cost = _cost(lot, placed) if pool.cost is None else pool.cost
    price = quota_price(cost, pool.quotas)
    marked = round(sum(placed.values()), 2)
    won, prize = pool_prize(lot, check, registered, queries.DB) if check else ([], None)
    return {
        "id": pool.pool_id,
        "name": pool.name,
        "lot": lot.lot_id,
        "contest": lot.target_contest,
        "cards": len(registered),
        "size": lot.card_size,
        "placed": len(placed) if pool.cards is None else len(pool.cards),
        "marked_price": quota_price(marked, pool.quotas),
        "cost": cost,
        "quotas": pool.quotas,
        "min_quotas": pool.min_quotas,
        "taken": pool.taken,
        "price": price,
        "people": len(pool.members),
        "missing": round(price * sum(m.quotas for m in pool.members if not m.paid), 2),
        "closed": pool.closed_at is not None,
        "checked": check is not None,
        "won": len(won),
        "best": max(registered_hits(check, registered).values(), default=0) if check else None,
        "prize": prize,
    }


def _delivery(sent: bool, failures: int) -> str:
    if sent:
        return "enviado"
    return "falhou" if failures >= MAX_FAILURES else "na_fila"


def _member_row(member: Member, pool: dict[str, Any]) -> dict[str, Any]:
    prize, checked = pool["prize"], pool["checked"]
    known = checked and prize is not None
    return {
        "id": member.member_id,
        "name": member.name,
        "phone": member.phone.removeprefix("55"),
        "quotas": member.quotas,
        "due": round(pool["price"] * member.quotas, 2),
        "paid": member.paid,
        "share": member_share(prize, member.quotas, pool["quotas"]) if known else None,
        "bets": _delivery(member.bets_sent, member.bets_failures) if pool["closed"] else None,
        "result": _delivery(member.result_sent, member.result_failures)
        if pool["closed"] and checked
        else None,
    }


def pools_view() -> dict[str, Any]:
    pools = load_pools(queries.DB)
    ids = [pool.lot_id for pool in pools]
    lots = {lot.lot_id: lot for lot in load_lot_cards(queries.DB, lot_ids=ids)}
    checks, placed = load_latest_checks(queries.DB), load_placed_bets(queries.DB, lot_ids=ids)
    rows = [
        _summary(pool, lots[pool.lot_id], checks.get(pool.lot_id), placed.get(pool.lot_id, {}))
        for pool in pools
    ]
    return {
        "pools": rows,
        "history": _history(pools, rows),
        "next": _next_draw(),
        "max_quotas": MAX_QUOTAS,
        "lots": [
            {
                "id": lot.lot_id,
                "cards": len(lot.cards),
                "size": lot.card_size,
                "contest": lot.target_contest,
                "cost": _cost(lot, {}),
            }
            for lot in open_lots(queries.DB)
        ],
    }


def _known_people(pools: list[PoolState], current: PoolState) -> list[dict[str, Any]]:
    """Quem já entrou em outro bolão, com o nome mais recente, para não digitar de novo."""
    inside = {member.phone for member in current.members}
    people: dict[str, dict[str, Any]] = {}
    for pool in pools:
        for member in pool.members:
            if member.phone not in inside:
                people.setdefault(
                    member.phone,
                    {
                        "name": member.name,
                        "phone": member.phone.removeprefix("55"),
                        "quotas": member.quotas,
                    },
                )
    return sorted(people.values(), key=lambda person: person["name"].casefold())


def pool_view(pool_id: int) -> dict[str, Any]:
    pools = load_pools(queries.DB)
    pool = next((pool for pool in pools if pool.pool_id == pool_id), None)
    if pool is None:
        raise queries.NotFound("Esse bolão não existe.")
    [lot] = load_lot_cards(queries.DB, lot_ids=[pool.lot_id])
    check = load_latest_checks(queries.DB).get(pool.lot_id)
    placed = load_placed_bets(queries.DB, lot_ids=[pool.lot_id]).get(pool.lot_id, {})
    summary = _summary(pool, lot, check, placed)
    message = None
    if pool.members:
        first = pool.members[0]
        if check:
            registered = _registered(pool, lot)
            won, prize = pool_prize(lot, check, registered, queries.DB)
            drawn = queries.contest_view(check.contest)["numbers"]
            message = result_text(
                pool, first, check.contest, drawn, summary["best"], won, prize
            )
        else:
            # Com algum cartão já marcado, o exemplo é o que sairia agora.
            shown = pool.cards or sorted(placed) or _registered(pool, lot)
            cost = pool.cost or round(sum(placed.values()), 2) or summary["cost"]
            message = bets_text(pool, first, lot, shown, cost)
    return {
        **summary,
        "drawn_already": check is None
        and (lot.target_contest or 0) <= queries.history().draws[-1].contest,
        "members": [_member_row(member, summary) for member in pool.members],
        "known": [] if summary["closed"] else _known_people(pools, pool),
        "message": message,
    }
