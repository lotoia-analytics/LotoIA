"""Leituras do painel: junta o que src/lotoia calcula no formato que a tela usa."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from math import comb
from typing import Any

from sqlalchemy import func

from lotoia.clients.draw_schedule import (
    SAO_PAULO,
    bets_close,
    next_contest,
    next_open_draw,
    resolve_open_contest,
)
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
from lotoia.operations.placed_bets import MAX_BET_SIZE, bet_cost, load_placed_bets
from lotoia.operations.turbo import Slot, next_slots
from lotoia.statistics.contest_queries import (
    BOARD_GROUPS,
    COLUMNS,
    LINES,
    QUERY_LABELS,
    ContestHistory,
    PatternCheck,
    parse_card,
    pattern_chance,
)
from lotoia.statistics.lot_report import PRIZE_HITS, build_lot_report, chance_prize_share
from lotoia.statistics.official_pattern_memory import (
    DRAW_SIZE,
    REPEAT,
    TOTAL_NUMBERS,
    OfficialPatternMemory,
    learn_official_patterns,
)
from lotoia.statistics.prize_value import BET_SIZE, PRIZE_TIERS, card_prize, total_prize

DB = DEFAULT_DATABASE_PATH
TURBO_SLOTS = 8
PRIZE_CONTESTS = 30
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


@dataclass(frozen=True)
class Lottery:
    """De onde saem as consultas: os concursos da Caixa ou os sorteios da Lotofácil Turbo."""

    history: Callable[[], ContestHistory]
    memory: Callable[[], OfficialPatternMemory]
    noun: str
    prize_hits: int
    smallest_card: int

    def label(self, text: str) -> str:
        return text.replace("concurso", self.noun)


CAIXA = Lottery(history, memory, "concurso", PRIZE_HITS, DRAW_SIZE)


def _check_rows(checks: Sequence[PatternCheck], lottery: Lottery) -> list[dict[str, Any]]:
    return [
        {
            "key": check.key,
            "label": lottery.label(check.label),
            "value": check.value,
            "low": check.low,
            "high": check.high,
            "inside": check.inside,
        }
        for check in checks
    ]


def _board(previous: Sequence[int]) -> list[dict[str, Any]]:
    """Grupos de dezenas que a tela realça no volante."""
    groups = {
        REPEAT: ("Repetidas", previous),
        "primos": ("Primas", BOARD_GROUPS["primos"][1]),
        "fibonacci": ("Fibonacci", BOARD_GROUPS["fibonacci"][1]),
        "moldura": ("Moldura", BOARD_GROUPS["moldura"][1]),
    }
    return [
        {"key": key, "label": label, "numbers": sorted(numbers)}
        for key, (label, numbers) in groups.items()
        if numbers
    ]


def contest_view(contest: int | None = None, lottery: Lottery = CAIXA) -> dict[str, Any]:
    past = lottery.history()
    position = len(past.draws) - 1 if contest is None else past.position(contest)
    if position is None:
        raise NotFound(f"O {lottery.noun} {contest} não está no banco.")
    draw = past.draws[position]
    before = past.position(draw.contest - 1)
    return {
        "contest": draw.contest,
        "date": draw.date,
        "numbers": sorted(draw.numbers),
        "first": past.draws[0].contest,
        "last": past.draws[-1].contest,
        "board": _board(past.draws[before].numbers if before is not None else ()),
        "checks": _check_rows(past.scoreboard(position, lottery.memory()), lottery),
    }


def recent_view(window: int, lottery: Lottery = CAIXA) -> list[dict[str, Any]]:
    past, bands = lottery.history(), lottery.memory()
    positions = range(max(0, len(past.draws) - window), len(past.draws))
    return [
        {
            "contest": past.draws[p].contest,
            "date": past.draws[p].date,
            "numbers": sorted(past.draws[p].numbers),
            "checks": _check_rows(past.scoreboard(p, bands), lottery),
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


def numbers_view(window: int, lottery: Lottery = CAIXA) -> dict[str, Any]:
    past = lottery.history()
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


def moves_view(window: int, lottery: Lottery = CAIXA) -> dict[str, Any]:
    past = lottery.history()
    window = _window(past, window)
    closed = {c.last_contest: c.length for c in past.cycles if not c.missing}
    return {
        "cycle": _cycle(past),
        "lengths": [
            {
                "length": row.length,
                "count": row.count,
                "share": row.share,
                "chance": row.chance,
                "last_contest": row.last_contest,
            }
            for row in past.cycle_lengths()
        ],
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


def patterns_view(key: str, window: int, lottery: Lottery = CAIXA) -> dict[str, Any]:
    if key not in QUERY_LABELS:
        raise NotFound("Padrão desconhecido.")
    past = lottery.history()
    window = _window(past, window)
    return {
        "window": window,
        "options": [{"key": k, "label": lottery.label(label)} for k, label in QUERY_LABELS.items()],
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


def lines_view(window: int, lottery: Lottery = CAIXA) -> dict[str, Any]:
    """Quantas dezenas saem em cada linha e em cada coluna do volante."""
    past = lottery.history()
    window = _window(past, window)

    def rows(keys: Sequence[str]) -> list[dict[str, Any]]:
        return [
            {
                "key": key,
                "numbers": list(BOARD_GROUPS[key][1]),
                "shares": past.group_shares(key, window),
                "last": int(past.features[key][-1]),
            }
            for key in keys
        ]

    return {
        "window": window,
        "last": past.draws[-1].contest,
        "chances": [
            pattern_chance(LINES[0], value) for value in range(len(BOARD_GROUPS[LINES[0]][1]) + 1)
        ],
        "lines": rows(LINES),
        "columns": rows(COLUMNS),
    }


def positions_view(window: int, lottery: Lottery = CAIXA) -> dict[str, Any]:
    past = lottery.history()
    window = _window(past, window)
    return {
        "window": window,
        "last": past.draws[-1].contest,
        "rows": [
            {
                "position": row.position,
                "top": [
                    {"number": number, "share": share, "chance": chance}
                    for number, share, chance in row.top
                ],
                "lowest": row.lowest,
                "highest": row.highest,
                "last": row.last,
            }
            for row in past.position_stats(window)
        ],
    }


def board_view(lottery: Lottery = CAIXA) -> list[dict[str, Any]]:
    """Os grupos do volante para um cartão do próximo concurso."""
    return _board(lottery.history().draws[-1].numbers)


def one_in(card_size: int) -> float:
    """Um cartão deste tamanho faz 15 acertos uma vez a cada tantos."""
    return comb(TOTAL_NUMBERS, DRAW_SIZE) / comb(card_size, DRAW_SIZE)


def prices_view() -> dict[str, Any]:
    """Preço, chance e prêmio de cada tamanho de cartão, com os valores de um concurso."""
    last = _history_version()[1]
    found = load_contest_prizes(DB, contests=range(max(1, last - PRIZE_CONTESTS + 1), last + 1))
    # O mais recente com as cinco faixas pagas; sem nenhum, o mais completo.
    contest = max(found, key=lambda number: (len(found[number]), number), default=None)
    prizes = found[contest] if contest else {}
    return {
        "contest": contest if prizes else None,
        "sizes": [
            {
                "size": size,
                "price": bet_cost(size),
                "bets": comb(size, BET_SIZE),
                "chance": chance_prize_share(size),
                "one_in": one_in(size),
                "prizes": {hits: card_prize(size, hits, prizes) for hits in PRIZE_TIERS},
            }
            for size in range(BET_SIZE, MAX_BET_SIZE + 1)
        ],
    }


def card_view(numbers: Sequence[int], lottery: Lottery = CAIXA) -> dict[str, Any]:
    past = lottery.history()
    card = parse_card(" ".join(map(str, numbers)))
    if len(card) < lottery.smallest_card:
        raise ValueError(f"O cartão precisa de {lottery.smallest_card} dezenas ou mais.")
    reading = past.read_card(card, lottery.memory())
    return {
        "numbers": list(reading.numbers),
        "checks": _check_rows(reading.checks, lottery),
        "chance": chance_prize_share(len(card), lottery.prize_hits),
        "contests": len(past.draws),
        "past_hits": {h: n for h, n in reading.past_hits.items() if h >= lottery.prize_hits},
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
    bets: Mapping[int, float],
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
        "bets": len(bets),
        "spent": round(sum(bets.values()), 2),
    }


def lots_view() -> list[dict[str, Any]]:
    lots, checks, waiting = load_lot_cards(DB), load_latest_checks(DB), checkable_lot_ids(DB)
    prizes = load_contest_prizes(DB, contests={check.contest for check in checks.values()})
    latest, bets = _history_version()[1], load_placed_bets(DB)
    return [
        _lot_row(
            lot, checks.get(lot.lot_id), waiting, prizes, latest, bets.get(lot.lot_id, {})
        )
        for lot in lots
    ]


def _lot(lot_id: int) -> LotCards:
    found = load_lot_cards(DB, lot_ids=[lot_id])
    if not found:
        raise NotFound(f"O lote {lot_id} não existe.")
    return found[0]


def _drawn(contest: int | None) -> list[int]:
    past = history()
    position = past.position(contest) if contest else None
    return [] if position is None else sorted(past.draws[position].numbers)


def bets_view(lot_id: int) -> dict[str, Any]:
    """Cartões do lote já marcados como apostados na Caixa."""
    bets = load_placed_bets(DB, lot_ids=[lot_id]).get(lot_id, {})
    return {"bet_cards": list(bets), "bets": len(bets), "spent": round(sum(bets.values()), 2)}


def lot_view(lot_id: int) -> dict[str, Any]:
    lot = _lot(lot_id)
    check = load_latest_checks(DB).get(lot_id)
    prizes = load_contest_prizes(DB, contests=[check.contest]) if check else {}
    latest = _history_version()[1]
    row = _lot_row(lot, check, checkable_lot_ids(DB), prizes, latest, {})
    cost = bet_cost(lot.card_size)
    return {
        **row,
        **bets_view(lot_id),
        "card_cost": cost,
        "can_bet": cost is not None and (lot.target_contest or 0) > latest,
        "open_contest": resolve_open_contest(DB),
        "drawn": _drawn(check.contest) if check else [],
        "all_cards": [list(card) for card in lot.cards],
        "prized_cards": _prized(lot, check, prizes[check.contest]) if check else [],
    }


# --- Cobertura -----------------------------------------------------------------


def coverage_report(
    bands: OfficialPatternMemory,
    cards: list[tuple[int, ...]],
    *,
    repeats: bool,
    lottery: Lottery = CAIXA,
) -> dict[str, Any]:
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
                "label": lottery.label(p.label),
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
    return coverage_report(memory(lot.target_contest), list(lot.cards), repeats=True)


def size_coverage(size: int, spread: bool) -> dict[str, Any]:
    lots = [
        lot
        for lot in load_lot_cards(DB)
        if lot.spread == spread and all(len(card) == size for card in lot.cards)
    ]
    if not lots:
        raise NotFound("Nenhum lote com esse tamanho.")
    cards = [card for lot in lots for card in lot.cards]
    return {**coverage_report(memory(), cards, repeats=False), "lots": len(lots)}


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


def next_draw() -> dict[str, Any]:
    """O concurso fica na tela até o resultado sair, mesmo com as apostas encerradas."""
    now = datetime.now(UTC)
    contest, closed_draw = next_contest(DB, now)
    draw = closed_draw or next_open_draw(now)
    return {
        "contest": contest,
        "draw_at": draw.astimezone(SAO_PAULO).isoformat(),
        "bets_close_at": bets_close(draw).astimezone(SAO_PAULO).isoformat(),
    }


def slot_row(slot: Slot) -> dict[str, Any]:
    return {"at": slot.at.isoformat(), "number": slot.number}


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
    latest, bets = _history_version()[1], load_placed_bets(DB)
    return {
        "next": next_draw(),
        "turbo": [slot_row(slot) for slot in next_slots(TURBO_SLOTS, db_path=DB)],
        "result": _latest_result(lots, checks),
        "latest_contest": contest_view(),
        "cycle": _cycle(history()),
        "waiting": [
            _lot_row(lot, None, waiting, {}, latest, bets.get(lot.lot_id, {}))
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
