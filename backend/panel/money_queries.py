"""Gastos e prêmios por mês, só com o que o dono marcou como apostado.

A aposta e o prêmio dela contam no mês em que ela foi marcada. A Caixa e a Lotofácil
Turbo têm contas separadas, como no resto do painel (ADR 055).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from backend.panel import queries, turbo_queries
from lotoia.clients.draw_schedule import SAO_PAULO
from lotoia.operations.contest_prizes import load_contest_prizes
from lotoia.operations.lot_cards import load_latest_checks, load_lot_cards
from lotoia.operations.placed_bets import load_bet_times
from lotoia.operations.pools import pooled_lots
from lotoia.operations.turbo import (
    PRIZE_HITS,
    PRIZE_PER_REAL,
    check_lot,
    load_lots,
    load_turbo_bets,
)
from lotoia.statistics.prize_value import card_prize


def _month(moment: datetime) -> str:
    return f"{moment.astimezone(SAO_PAULO):%Y-%m}"


def _row(
    *,
    lot: int,
    size: int,
    cards: int,
    placed_at: datetime,
    spent: float,
    waiting: float,
    prizes: Sequence[float | None],
    contest: int | None = None,
) -> dict[str, Any]:
    """`prizes` traz um valor por cartão premiado; None é prêmio ainda sem valor publicado."""
    return {
        "lot": lot,
        "size": size,
        "cards": cards,
        "contest": contest,
        "at": placed_at.isoformat(),
        "month": _month(placed_at),
        "spent": round(spent, 2),
        "waiting": round(waiting, 2),
        "back": round(sum(value for value in prizes if value is not None), 2),
        "prized": len(prizes),
        "unknown": sum(value is None for value in prizes),
    }


def _sum(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    spent, back, waiting = (
        round(sum(row[key] for row in rows), 2) for key in ("spent", "back", "waiting")
    )
    return {
        "spent": spent,
        "back": back,
        "balance": round(back - spent, 2),
        "waiting": waiting,
        "cards": sum(row["cards"] for row in rows),
        "prized": sum(row["prized"] for row in rows),
        "unknown": sum(row["unknown"] for row in rows),
    }


def _by_month(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Meses do mais novo ao mais antigo, cada um com as apostas dele."""
    rows.sort(key=lambda row: row["at"], reverse=True)
    months: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        months.setdefault(row["month"], []).append(row)
    return {
        "total": _sum(rows),
        "months": [
            {"month": month, **_sum(bets), "bets": bets}
            for month, bets in sorted(months.items(), reverse=True)
        ],
    }


def caixa_view() -> dict[str, Any]:
    # O dinheiro do bolão é do grupo e tem conta própria.
    pooled = pooled_lots(queries.DB)
    bets = {lot: placed for lot, placed in load_bet_times(queries.DB).items() if lot not in pooled}
    lots = {lot.lot_id: lot for lot in load_lot_cards(queries.DB, lot_ids=list(bets))}
    checks = {lot: c for lot, c in load_latest_checks(queries.DB).items() if lot in bets}
    prizes = load_contest_prizes(queries.DB, contests={c.contest for c in checks.values()})
    rows = []
    for lot_id, placed in bets.items():
        lot, check = lots[lot_id], checks.get(lot_id)
        months: dict[str, list[int]] = {}
        for card, (_, placed_at) in placed.items():
            months.setdefault(_month(placed_at), []).append(card)
        for cards in months.values():
            spent = sum(placed[card][0] for card in cards)
            hits = [check.hits[card - 1] for card in cards] if check else []
            rows.append(
                _row(
                    lot=lot_id,
                    size=lot.card_size,
                    cards=len(cards),
                    placed_at=min(placed[card][1] for card in cards),
                    spent=spent,
                    waiting=0 if check else spent,
                    prizes=[
                        card_prize(lot.card_size, hit, prizes[check.contest])
                        for hit in hits
                        if hit >= queries.PRIZE_HITS
                    ]
                    if check
                    else [],
                    contest=check.contest if check else lot.target_contest,
                )
            )
    return _by_month(rows)


def turbo_view() -> dict[str, Any]:
    bets = load_turbo_bets(queries.DB)
    lots = [lot for lot in load_lots(queries.DB) if lot.lot_id in bets]
    results = turbo_queries.results_for(lots)
    rows = []
    for lot in lots:
        bet = bets[lot.lot_id]
        checked = check_lot(lot, results)
        per_draw = bet.stake * len(lot.cards)
        hits = [hit for _, _, values in checked for hit in values if hit >= PRIZE_HITS]
        rows.append(
            _row(
                lot=lot.lot_id,
                size=lot.card_size,
                cards=len(lot.cards),
                placed_at=bet.placed_at,
                spent=per_draw * len(checked),
                waiting=per_draw * sum(draw is None for _, draw, _ in checked),
                prizes=[bet.stake * PRIZE_PER_REAL[lot.card_size]] * len(hits),
            )
        )
    return _by_month(rows)
