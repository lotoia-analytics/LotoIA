"""Leituras do painel: junta o que src/lotoia calcula no formato que a tela usa."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

from sqlalchemy import func

from lotoia.clients.draw_schedule import SAO_PAULO, bets_close, next_open_draw, resolve_open_contest
from lotoia.data.loader import load_draws_from_database
from lotoia.database.database import (
    DEFAULT_DATABASE_PATH,
    LotofacilOfficialHistory,
    ReconciliationGame,
    get_session,
)
from lotoia.operations.contest_prizes import load_contest_prizes
from lotoia.operations.generation_performance import load_generation_performance
from lotoia.operations.lot_cards import LotCards, LotCheck, load_latest_checks, load_lot_cards
from lotoia.operations.lot_checking import checkable_lot_ids
from lotoia.statistics.contest_queries import (
    QUERY_LABELS,
    ContestHistory,
    PatternCheck,
    parse_card,
)
from lotoia.statistics.lot_report import PRIZE_HITS, build_lot_report, chance_prize_share
from lotoia.statistics.official_pattern_memory import (
    DRAW_SIZE,
    OfficialPatternMemory,
    learn_official_patterns,
    to_matrix,
)
from lotoia.statistics.prize_value import card_prize, total_prize

DB = DEFAULT_DATABASE_PATH
MAX_SIMULATED = 50
PRIZED, NO_PRIZE, WAITING, OUTSIDE = "premiado", "sem_premio", "a_conferir", "fora"


class NotFound(LookupError):
    """O que a tela pediu não existe; a mensagem vai para ela."""


# --- Concursos -----------------------------------------------------------------


def _history_version() -> tuple[int, int]:
    """Muda quando entra um concurso; é a chave do histórico guardado na memória."""
    with get_session(DB) as session:
        count, last = session.query(
            func.count(LotofacilOfficialHistory.contest_number),
            func.max(LotofacilOfficialHistory.contest_number),
        ).one()
    return int(count or 0), int(last or 0)


@lru_cache(maxsize=1)
def _history(_version: tuple[int, int]) -> ContestHistory:
    return ContestHistory.build(load_draws_from_database(DB))


def history() -> ContestHistory:
    return _history(_history_version())


@lru_cache(maxsize=32)
def _memory(_version: tuple[int, int], before: int | None) -> OfficialPatternMemory:
    return learn_official_patterns(_history(_version).draws, before_contest=before)


def memory(before: int | None = None) -> OfficialPatternMemory:
    return _memory(_history_version(), before)


def _check_rows(checks: Sequence[PatternCheck]) -> list[dict[str, Any]]:
    return [
        {
            "key": check.key,
            "label": check.label,
            "value": check.value,
            "low": check.low,
            "high": check.high,
            "inside": check.inside,
        }
        for check in checks
    ]


def contest_view(contest: int | None = None) -> dict[str, Any]:
    past = history()
    position = len(past.draws) - 1 if contest is None else past.position(contest)
    if position is None:
        raise NotFound(f"O concurso {contest} não está no banco.")
    draw = past.draws[position]
    return {
        "contest": draw.contest,
        "date": draw.date,
        "numbers": sorted(draw.numbers),
        "first": past.draws[0].contest,
        "last": past.draws[-1].contest,
        "checks": _check_rows(past.scoreboard(position, memory())),
    }


def recent_view(window: int) -> list[dict[str, Any]]:
    past, bands = history(), memory()
    positions = range(max(0, len(past.draws) - window), len(past.draws))
    return [
        {
            "contest": past.draws[p].contest,
            "date": past.draws[p].date,
            "numbers": sorted(past.draws[p].numbers),
            "checks": _check_rows(past.scoreboard(p, bands)),
        }
        for p in reversed(positions)
    ]


def _number_rows(past: ContestHistory, window: int) -> list[dict[str, Any]]:
    return [
        {
            "number": row.number,
            "count": row.count,
            "share": row.share,
            "level": row.level,
            "delay": row.delay,
            "longest_delay": row.longest_delay,
            "longest_streak": row.longest_streak,
        }
        for row in past.number_stats(window)
    ]


def _window(past: ContestHistory, window: int) -> int:
    """Zero quer dizer todos os concursos."""
    return min(window, len(past.draws)) or len(past.draws)


def numbers_view(window: int) -> dict[str, Any]:
    past = history()
    window = _window(past, window)
    return {"window": window, "numbers": _number_rows(past, window)}


def _cycle(past: ContestHistory) -> dict[str, Any]:
    current = past.cycles[-1]
    closed = [cycle.length for cycle in past.cycles if not cycle.missing]
    return {
        "first": current.first_contest,
        "last": current.last_contest,
        "length": current.length,
        "missing": list(current.missing),
        "closed": len(closed),
        "mean": sum(closed) / len(closed) if closed else None,
        "longest": max(closed, default=None),
    }


def moves_view(window: int) -> dict[str, Any]:
    past = history()
    window = _window(past, window)
    closed = {c.last_contest: c.length for c in past.cycles if not c.missing}
    return {
        "cycle": _cycle(past),
        "draws": [
            {
                "contest": draw.contest,
                "numbers": sorted(draw.numbers),
                "closed": closed.get(draw.contest),
            }
            for draw in reversed(past.draws[-window:])
        ],
        "numbers": _number_rows(past, window),
    }


def patterns_view(key: str, window: int) -> dict[str, Any]:
    if key not in QUERY_LABELS:
        raise NotFound("Padrão desconhecido.")
    past = history()
    window = _window(past, window)
    return {
        "window": window,
        "options": [{"key": k, "label": label} for k, label in QUERY_LABELS.items()],
        "rows": [
            {
                "value": row.value,
                "count": row.count,
                "share": row.share,
                "chance": row.chance,
                "last_contest": row.last_contest,
                "delay": row.delay,
            }
            for row in past.pattern_values(key, window)
        ],
    }


def card_view(numbers: Sequence[int]) -> dict[str, Any]:
    past = history()
    reading = past.read_card(parse_card(" ".join(map(str, numbers))), memory())
    return {
        "numbers": list(reading.numbers),
        "checks": _check_rows(reading.checks),
        "chance": reading.prize_chance,
        "contests": len(past.draws),
        "past_hits": reading.past_hits,
    }


def memory_view() -> dict[str, Any]:
    bands = memory()
    return {
        "draws": bands.draws_count,
        "first": bands.first_contest,
        "last": bands.last_contest,
        "patterns": [
            {
                "label": p.label,
                "low": p.low,
                "high": p.high,
                "observed_mean": p.observed_mean,
                "chance_mean": p.chance_mean,
                "observed_share": p.observed_share,
                "chance_share": p.chance_share,
            }
            for p in bands.patterns
        ],
    }


# --- Lotes ---------------------------------------------------------------------


def _card_value(card: Sequence[int], hits: int, prizes: Mapping[int, float]) -> float | None:
    return card_prize(len(card), hits, prizes)


def _prized(lot: LotCards, check: LotCheck, prizes: Mapping[int, float]) -> list[dict[str, Any]]:
    if len(check.hits) != len(lot.cards):
        return []
    rows = [
        {
            "lot": lot.lot_id,
            "card": index,
            "numbers": list(card),
            "hits": hits,
            "value": _card_value(card, hits, prizes),
        }
        for index, (card, hits) in enumerate(zip(lot.cards, check.hits, strict=True), start=1)
        if hits >= PRIZE_HITS
    ]
    return sorted(rows, key=lambda row: (-row["hits"], row["card"]))


def _situation(lot_id: int, check: LotCheck | None, waiting: set[int]) -> str:
    if check is not None:
        return PRIZED if max(check.hits, default=0) >= PRIZE_HITS else NO_PRIZE
    return WAITING if lot_id in waiting else OUTSIDE


def _lot_row(
    lot: LotCards,
    check: LotCheck | None,
    waiting: set[int],
    prizes: Mapping[int, Mapping[int, float]],
    latest: int,
) -> dict[str, Any]:
    prized = [h for h in check.hits if h >= PRIZE_HITS] if check else []
    values = prizes.get(check.contest, {}) if check else {}
    situation = _situation(lot.lot_id, check, waiting)
    return {
        "id": lot.lot_id,
        "date": lot.created_at.isoformat(),
        "size": lot.card_size,
        "cards": len(lot.cards),
        "spread": lot.spread,
        "situation": situation,
        "contest": check.contest if check else lot.target_contest,
        "ready": situation == WAITING and 0 < (lot.target_contest or 0) <= latest,
        "prized": len(prized),
        "best": max(prized, default=None),
        "value": total_prize(card_prize(lot.card_size, h, values) for h in prized)
        if prized
        else None,
    }


def lots_view() -> list[dict[str, Any]]:
    lots, checks, waiting = load_lot_cards(DB), load_latest_checks(DB), checkable_lot_ids(DB)
    prizes = load_contest_prizes(DB, contests={check.contest for check in checks.values()})
    latest = _history_version()[1]
    return [_lot_row(lot, checks.get(lot.lot_id), waiting, prizes, latest) for lot in lots]


def _lot(lot_id: int) -> LotCards:
    found = load_lot_cards(DB, lot_ids=[lot_id])
    if not found:
        raise NotFound(f"O lote {lot_id} não existe.")
    return found[0]


def _drawn(contest: int | None) -> list[int]:
    past = history()
    position = past.position(contest) if contest else None
    return [] if position is None else sorted(past.draws[position].numbers)


def lot_view(lot_id: int) -> dict[str, Any]:
    lot = _lot(lot_id)
    check = load_latest_checks(DB).get(lot_id)
    prizes = load_contest_prizes(DB, contests=[check.contest]) if check else {}
    row = _lot_row(lot, check, checkable_lot_ids(DB), prizes, _history_version()[1])
    return {
        **row,
        "drawn": _drawn(check.contest) if check else [],
        "all_cards": [list(card) for card in lot.cards],
        "prized_cards": _prized(lot, check, prizes[check.contest]) if check else [],
    }


def simulation_view(lot_id: int, first: int | None, last: int | None, window: int) -> dict[str, Any]:
    """Compara o lote com outros concursos. Não grava nada."""
    lot, past = _lot(lot_id), history()
    if first is None or last is None:
        chosen = past.contests >= past.contests[-min(window, len(past.contests))]
    else:
        chosen = (past.contests >= first) & (past.contests <= last)
    contests = past.contests[chosen]
    if not len(contests):
        raise NotFound("Nenhum concurso nesse intervalo.")
    if len(contests) > MAX_SIMULATED:
        raise ValueError(f"Escolha até {MAX_SIMULATED} concursos por vez.")
    hits = past.matrix[chosen] @ to_matrix(lot.cards).T
    prized = hits >= PRIZE_HITS
    return {
        "lot": lot_id,
        "size": lot.card_size,
        "cards": len(lot.cards),
        "first": int(contests[0]),
        "last": int(contests[-1]),
        "contests": len(contests),
        "contests_with_prize": int(prized.any(axis=1).sum()),
        "prized_cards": int(prized.sum()),
        "best": int(hits.max()) if prized.any() else None,
        "tiers": {tier: int((hits == tier).sum()) for tier in range(PRIZE_HITS, DRAW_SIZE + 1)},
        "rows": [
            {"contest": int(c), "prized": int(row.sum()), "best": int(values.max())}
            for c, row, values in zip(contests, prized, hits, strict=True)
            if row.any()
        ][::-1],
    }


# --- Cobertura -----------------------------------------------------------------


def _report(bands: OfficialPatternMemory, cards: list[tuple[int, ...]], *, repeats: bool) -> dict[str, Any]:
    report = build_lot_report(bands, cards, include_repeats=repeats)
    return {
        "size": report.card_size,
        "cards": report.cards,
        "inside_all": report.inside_all,
        "mean_overlap": report.mean_overlap if report.cards > 1 else None,
        "chance_overlap": report.chance_overlap,
        "repeated": report.repeated_cards,
        "counts": report.number_counts,
        "patterns": [
            {
                "label": p.label,
                "low": p.low,
                "high": p.high,
                "lowest": p.lowest,
                "highest": p.highest,
                "inside": p.inside,
            }
            for p in report.patterns
        ],
    }


def lot_coverage(lot_id: int) -> dict[str, Any]:
    lot = _lot(lot_id)
    # Só os concursos anteriores ao do lote: o resultado dele não entra na leitura.
    return _report(memory(lot.target_contest), list(lot.cards), repeats=True)


def size_coverage(size: int, spread: bool) -> dict[str, Any]:
    lots = [
        lot
        for lot in load_lot_cards(DB)
        if lot.spread == spread and all(len(card) == size for card in lot.cards)
    ]
    if not lots:
        raise NotFound("Nenhum lote com esse tamanho.")
    cards = [card for lot in lots for card in lot.cards]
    return {**_report(memory(), cards, repeats=False), "lots": len(lots)}


# --- Início --------------------------------------------------------------------


def _latest_result(lots: Sequence[LotCards], checks: Mapping[int, LotCheck]) -> dict[str, Any] | None:
    """Todos os lotes conferidos no concurso mais recente."""
    if not checks:
        return None
    contest = max(check.contest for check in checks.values())
    prizes = load_contest_prizes(DB, contests=[contest])[contest]
    done = [
        (lot, checks[lot.lot_id])
        for lot in lots
        if lot.lot_id in checks and checks[lot.lot_id].contest == contest
    ]
    prized = [row for lot, check in done for row in _prized(lot, check, prizes)]
    prized.sort(key=lambda row: (-row["hits"], -row["lot"], row["card"]))
    return {
        "contest": contest,
        "drawn": _drawn(contest),
        "lots": [lot.lot_id for lot, _ in done],
        "cards": sum(len(lot.cards) for lot, _ in done),
        "prized": prized,
        "value": total_prize(row["value"] for row in prized) if prized else None,
    }


def _next_draw() -> dict[str, Any]:
    draw = next_open_draw(datetime.now(UTC))
    return {
        "contest": resolve_open_contest(DB),
        "draw_at": draw.astimezone(SAO_PAULO).isoformat(),
        "bets_close_at": bets_close(draw).astimezone(SAO_PAULO).isoformat(),
    }


def _totals() -> dict[str, Any]:
    with get_session(DB) as session:
        counts = {
            int(hits): int(count)
            for hits, count in session.query(
                ReconciliationGame.hits, func.count(ReconciliationGame.id)
            ).group_by(ReconciliationGame.hits)
        }
    tiers = {tier: counts.get(tier, 0) for tier in range(PRIZE_HITS, DRAW_SIZE + 1)}
    return {"checked": sum(counts.values()), "prized": sum(tiers.values()), "tiers": tiers}


def home_view() -> dict[str, Any]:
    lots, checks, waiting = load_lot_cards(DB), load_latest_checks(DB), checkable_lot_ids(DB)
    latest = _history_version()[1]
    return {
        "next": _next_draw(),
        "result": _latest_result(lots, checks),
        "latest_contest": contest_view(),
        "cycle": _cycle(history()),
        "waiting": [
            _lot_row(lot, None, waiting, {}, latest)
            for lot in lots
            if lot.lot_id in waiting and lot.lot_id not in checks
        ],
        "performance": [
            {
                "size": row.card_size,
                "spread": row.spread,
                "lots": row.lots,
                "cards": row.cards,
                "prized": row.prized_cards,
                "chance": chance_prize_share(row.card_size),
                "best": row.best_hits if row.best_hits >= PRIZE_HITS else None,
            }
            for row in load_generation_performance(DB)
        ],
        "totals": _totals(),
    }
