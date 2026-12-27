"""Leituras da Lotofácil Turbo para a tela. Nada aqui lê os lotes ou os prêmios da Caixa."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from functools import lru_cache
from math import comb
from pathlib import Path
from typing import Any

from backend.panel import queries
from lotoia.clients.draw_schedule import SAO_PAULO
from lotoia.models.draw import Draw as HistoryDraw
from lotoia.operations.turbo import (
    CARD_SIZES,
    DRAW_EVERY,
    MAX_CARDS,
    MAX_DRAWS_PER_LOT,
    PRIZE_HITS,
    PRIZE_PER_REAL,
    STAKES,
    Draw,
    Lot,
    check_lot,
    load_lots,
    load_results,
    load_turbo_bets,
    next_slots,
    results_version,
)
from lotoia.statistics.contest_queries import ContestHistory
from lotoia.statistics.official_pattern_memory import (
    DRAW_SIZE,
    TOTAL_NUMBERS,
    OfficialPatternMemory,
    learn_official_patterns,
)

WAITING_SHOWN = 5
CHECKED_SHOWN = 3


# --- Histórico para as consultas -------------------------------------------------


@lru_cache(maxsize=1)
def _history(db_path: Path, _version: tuple[int, int]) -> ContestHistory:
    draws = load_results(db_path)
    if not draws:
        raise queries.NotFound("Nenhum resultado da Lotofácil Turbo ainda.")
    return ContestHistory.build(
        [
            HistoryDraw(
                contest=draw.number,
                date=f"{draw.scheduled_at.astimezone(SAO_PAULO):%d/%m/%Y às %Hh}",
                numbers=list(draw.numbers),
            )
            for draw in draws
        ]
    )


@lru_cache(maxsize=32)
def _memory(db_path: Path, version: tuple[int, int], before: int | None) -> OfficialPatternMemory:
    return learn_official_patterns(_history(db_path, version).draws, before_contest=before)


def history() -> ContestHistory:
    return _history(queries.DB, results_version(queries.DB))


def memory(before: int | None = None) -> OfficialPatternMemory:
    return _memory(queries.DB, results_version(queries.DB), before)


TURBO = queries.Lottery(history, memory, "sorteio", PRIZE_HITS, CARD_SIZES[0])


# --- Telas -----------------------------------------------------------------------


def _draw_row(draw: Draw) -> dict[str, Any]:
    return {
        "number": draw.number,
        "at": draw.scheduled_at.isoformat(),
        "numbers": list(draw.numbers),
    }


def results_for(lots: list[Lot]) -> dict[datetime, Draw]:
    if not lots:
        return {}
    since = min(lot.draw_times[0] for lot in lots)
    return {draw.scheduled_at: draw for draw in load_results(queries.DB, since=since)}


def _lot_row(lot: Lot, results: Mapping[datetime, Draw]) -> dict[str, Any]:
    checked = check_lot(lot, results)
    hits = [value for _, _, values in checked for value in values]
    prized = sum(value >= PRIZE_HITS for value in hits)
    drawn = [(draw, values) for _, draw, values in checked if draw]
    pending = [at for at, draw, _ in checked if draw is None]
    return {
        "id": lot.lot_id,
        "date": lot.created_at.isoformat(),
        "size": lot.card_size,
        "cards": len(lot.cards),
        "spread": True,  # Todos saem do gerador atual (ADR 052).
        "first": lot.draw_times[0].isoformat(),
        "last": lot.draw_times[-1].isoformat(),
        "draws": len(checked),
        "done": len(drawn),
        # O próximo sorteio sem resultado e o último já conferido.
        "pending": pending[0].isoformat() if pending else None,
        "last_check": {**_draw_row(drawn[-1][0]), "best": max(drawn[-1][1])} if drawn else None,
        "best": max(hits, default=None),
        "prized": prized,
        # Por R$ 1 em cada cartão: o painel não sabe quanto foi apostado.
        "prize_per_real": round(prized * PRIZE_PER_REAL[lot.card_size], 2),
    }


def lots_view() -> list[dict[str, Any]]:
    lots = load_lots(queries.DB)
    results = results_for(lots)
    return [_lot_row(lot, results) for lot in lots]


def _lot(lot_id: int) -> Lot:
    found = load_lots(queries.DB, lot_id=lot_id)
    if not found:
        raise queries.NotFound(f"O lote {lot_id} da Lotofácil Turbo não existe.")
    return found[0]


def lot_view(lot_id: int) -> dict[str, Any]:
    lot = _lot(lot_id)
    results, bet = results_for([lot]), load_turbo_bets(queries.DB).get(lot_id)
    return {
        **_lot_row(lot, results),
        "all_cards": [list(card) for card in lot.cards],
        "checks": [
            {
                "at": at.isoformat(),
                "number": draw.number if draw else None,
                "drawn": list(draw.numbers) if draw else [],
                "hits": hits,
            }
            for at, draw, hits in check_lot(lot, results)
        ],
        "stakes": list(STAKES),
        "stake": bet.stake if bet else None,
        "spent": bet.stake * len(lot.cards) * len(lot.draw_times) if bet else 0,
    }


def lot_coverage(lot_id: int) -> dict[str, Any]:
    lot = _lot(lot_id)
    # Só os sorteios anteriores ao primeiro do lote: o resultado dele não entra na leitura.
    from_first = load_results(queries.DB, since=lot.draw_times[0])
    before = from_first[-1].number if from_first else None
    return queries.coverage_report(memory(before), list(lot.cards), repeats=True, lottery=TURBO)


def size_coverage(size: int) -> dict[str, Any]:
    lots = [lot for lot in load_lots(queries.DB) if lot.card_size == size]
    if not lots:
        raise queries.NotFound("Nenhum lote com esse tamanho.")
    cards = [card for lot in lots for card in lot.cards]
    report = queries.coverage_report(memory(), cards, repeats=False, lottery=TURBO)
    return {**report, "lots": len(lots)}


def _missing(latest: Draw | None, now: datetime) -> int:
    """Quantos sorteios já aconteceram depois do último resultado lido."""
    return max(0, (now - latest.scheduled_at) // DRAW_EVERY) if latest else 0


def home_view() -> dict[str, Any]:
    results = load_results(queries.DB, limit=1)
    latest = results[0] if results else None
    lots = lots_view()
    return {
        "caixa": queries.next_draw(),
        "slots": [
            queries.slot_row(slot) for slot in next_slots(MAX_DRAWS_PER_LOT, db_path=queries.DB)
        ],
        "latest": _draw_row(latest) if latest else None,
        "missing": _missing(latest, datetime.now(UTC)),
        "waiting": [lot for lot in lots if lot["pending"]][:WAITING_SHOWN],
        "checked": sorted(
            (lot for lot in lots if lot["last_check"]),
            key=lambda lot: lot["last_check"]["at"],
            reverse=True,
        )[:CHECKED_SHOWN],
        "totals": {
            "lots": len(lots),
            "checked": sum(lot["cards"] * lot["done"] for lot in lots),
            "prized": sum(lot["prized"] for lot in lots),
            "best": max((lot["best"] for lot in lots if lot["best"] is not None), default=None),
        },
        "sizes": [
            {
                "size": size,
                "one_in": comb(TOTAL_NUMBERS, DRAW_SIZE) / comb(size, DRAW_SIZE),
                "prize": PRIZE_PER_REAL[size],
            }
            for size in CARD_SIZES
        ],
        "max_cards": MAX_CARDS,
        "max_draws": MAX_DRAWS_PER_LOT,
    }


def draws_view(window: int) -> dict[str, Any]:
    results = load_results(queries.DB, limit=window)
    if not results:
        return {"draws": [], "numbers": [], "stored": 0}
    past = history()
    return {
        "stored": len(past.draws),
        "draws": [_draw_row(draw) for draw in results],
        "numbers": [
            {"number": row.number, "count": row.count, "share": row.share, "delay": row.delay}
            for row in past.number_stats(window)
        ],
    }
