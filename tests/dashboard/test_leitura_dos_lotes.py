"""Leituras dos lotes no painel: padrões, resultado e históricos (ADR 053)."""

from __future__ import annotations

from datetime import UTC, datetime
from itertools import combinations, islice
from pathlib import Path

import numpy as np
import pytest

from dashboard.institutional_lot_coverage import performance_rows
from dashboard.institutional_lot_history import (
    NO_PRIZE,
    OUTSIDE,
    PRIZED,
    WAITING,
    card_rows,
    early_check_warning,
    history_rows,
)
from lotoia.database.database import (
    GeneratedGame,
    GenerationEvent,
    ReconciliationGame,
    ReconciliationRun,
    create_database,
    get_session,
)
from lotoia.models.draw import Draw
from lotoia.operations.lot_cards import (
    LotCards,
    LotCheck,
    load_latest_checks,
    load_lot_cards,
)
from lotoia.statistics.lot_report import (
    build_lot_report,
    chance_prize_share,
)
from lotoia.statistics.official_pattern_memory import (
    LABELS,
    REPEAT,
    OfficialPatternMemory,
    learn_official_patterns,
)

CARD_A = tuple(range(1, 16))
CARD_B = tuple(range(11, 26))


@pytest.fixture(scope="module")
def memory() -> OfficialPatternMemory:
    rng = np.random.default_rng(7)
    return learn_official_patterns(
        [
            Draw(
                contest=contest,
                date="01/01/2020",
                numbers=sorted(int(n) + 1 for n in rng.permutation(25)[:15]),
            )
            for contest in range(1, 401)
        ]
    )


def _add_lot(session, *, spread: bool, cards, hits=(), contest: int = 100) -> int:
    event = GenerationEvent(
        seed=1,
        strategy="teste",
        generated_games=[],
        context_json={"spread_generation": {"seed": 1}} if spread else {},
        ml_enabled=0,
        ranking_score=0.0,
        execution_time_ms=0.0,
    )
    session.add(event)
    session.flush()
    for index, card in enumerate(cards, start=1):
        session.add(
            GeneratedGame(
                generation_event_id=event.id,
                game_index=index,
                numbers=list(card),
                target_contest=contest,
            )
        )
    if hits:
        run = ReconciliationRun(
            generation_event_id=event.id,
            contest_id=contest,
            source="teste",
            status="reconciled",
            prize_count=0,
            total_hits=sum(hits),
            best_hits=max(hits),
            payload={},
        )
        session.add(run)
        session.flush()
        for index, (card, value) in enumerate(zip(cards, hits, strict=True), start=1):
            session.add(
                ReconciliationGame(
                    reconciliation_run_id=run.id,
                    generation_event_id=event.id,
                    contest_id=contest,
                    game_index=index,
                    numbers=list(card),
                    hits=value,
                    matched_numbers=[],
                    prize_status="",
                    prize_tier="",
                    context_json={},
                )
            )
    return event.id


@pytest.fixture
def database(tmp_path: Path) -> tuple[Path, dict[str, int]]:
    path = tmp_path / "lotes.db"
    create_database(path)
    with get_session(path) as session:
        ids = {
            "antigo": _add_lot(
                session, spread=False, cards=(CARD_A, CARD_B), hits=(12, 8)
            ),
            "novo": _add_lot(
                session, spread=True, cards=(CARD_B, CARD_A), hits=(9, 11)
            ),
            "aberto": _add_lot(session, spread=True, cards=(CARD_A,), contest=101),
        }
        session.commit()
    return path, ids


def test_chance_values_match_the_official_odds() -> None:
    # Caixa: 1 em 11, 59, 691, 21.791 e 3.268.760 para 11 a 15 acertos.
    assert chance_prize_share(15) == pytest.approx(
        1 / 11.4 + 1 / 59.7 + 1 / 691.8 + 1 / 21_791.7 + 1 / 3_268_760, rel=0.01
    )


def test_lot_report_counts_patterns_overlap_and_numbers(
    memory: OfficialPatternMemory,
) -> None:
    report = build_lot_report(memory, [CARD_A, CARD_B, CARD_A])

    assert report.cards == 3
    assert report.repeated_cards == 1
    assert report.mean_overlap == pytest.approx((5 + 15 + 5) / 3)
    assert report.chance_overlap == 9
    assert report.number_counts[1] == 2
    assert report.number_counts[13] == 3
    # Quinze dezenas seguidas nunca cabem na faixa de sequência.
    assert report.inside_all == 0
    assert len(report.patterns) == len(LABELS)


def test_lot_report_agrees_with_the_generator_filter(
    memory: OfficialPatternMemory,
) -> None:
    from lotoia.generation.spread_batch import generate_spread_batch

    batch = generate_spread_batch(memory, count=10, card_size=17, seed=3)
    report = build_lot_report(memory, [card.numbers for card in batch.cards])

    assert report.inside_all == sum(card.within_patterns for card in batch.cards)
    assert report.mean_overlap == pytest.approx(batch.mean_overlap)


def test_lot_report_can_leave_the_previous_contest_out(
    memory: OfficialPatternMemory,
) -> None:
    report = build_lot_report(memory, [CARD_A], include_repeats=False)
    assert LABELS[REPEAT] not in {row.label for row in report.patterns}


@pytest.mark.parametrize("cards", [[], [CARD_A, (*CARD_A, 16)]])
def test_lot_report_rejects_mixed_or_empty_lots(
    memory: OfficialPatternMemory, cards: list[tuple[int, ...]]
) -> None:
    with pytest.raises(ValueError):
        build_lot_report(memory, cards)


def test_performance_separates_the_generators(database) -> None:
    path, _ = database
    rows = {row["Gerador"]: row for row in performance_rows(path)}

    assert rows["Anterior"]["Melhor prêmio"] == "12"
    assert rows["Atual (espalhado)"]["Melhor prêmio"] == "11"
    assert rows["Atual (espalhado)"]["Taxa de prêmio"] == "50,0%"
    assert rows["Atual (espalhado)"]["Premiados"] == "1 de 2"
    assert rows["Atual (espalhado)"]["Lotes"] == 1


def test_history_shows_every_lot_and_its_situation(database) -> None:
    path, ids = database
    lots, checks = load_lot_cards(path), load_latest_checks(path)

    rows = {r["Lote"]: r for r in history_rows(lots, checks, {ids["aberto"]}, {})}

    assert [lot.lot_id for lot in lots] == sorted(ids.values(), reverse=True)
    assert rows[ids["antigo"]]["Situação"] == PRIZED
    assert rows[ids["antigo"]]["Premiados"] == "1 de 2"
    assert rows[ids["aberto"]]["Situação"] == WAITING
    assert rows[ids["aberto"]]["Concurso"] == 101
    closed = {r["Lote"]: r for r in history_rows(lots, checks, set(), {})}
    assert closed[ids["aberto"]]["Situação"] == OUTSIDE


def test_checked_lot_shows_only_the_prized_cards(database) -> None:
    path, ids = database
    lot = load_lot_cards(path, lot_ids=[ids["novo"]])[0]

    rows = card_rows(lot, load_latest_checks(path)[ids["novo"]], {11: 7.0})

    assert [(row["Cartão"], row["Acertos"]) for row in rows] == [(2, 11)]
    assert rows[0]["Valor do prêmio"] == "R$ 7,00"
    assert rows[0]["Dezenas"].startswith("01 02 03")


def test_lot_without_prize_stays_in_the_history_and_lists_no_card() -> None:
    cards = tuple(islice(combinations(range(1, 26), 15), 2))
    lot = LotCards(1, datetime.now(UTC), 101, True, cards)
    check = LotCheck(1, 101, datetime.now(UTC), (10, 9))
    [row] = history_rows([lot], {1: check}, set(), {})
    assert row["Situação"] == NO_PRIZE
    assert row["Premiados"] == "0 de 2"
    assert row["Melhor prêmio"] == row["Valor do prêmio"] == "—"
    assert card_rows(lot, check, {}) == []


def test_waiting_cards_have_no_hits() -> None:
    cards = tuple(islice(combinations(range(1, 26), 15), 2))
    lot = LotCards(1, datetime.now(UTC), 101, True, cards)
    assert set(card_rows(lot, None, {})[0]) == {"Cartão", "Dezenas"}


def test_warns_before_checking_a_lot_whose_contest_was_not_drawn(database) -> None:
    path, ids = database
    warning = early_check_warning(path, [ids["aberto"]], 100)
    assert warning is not None and "concurso 101" in warning
    assert early_check_warning(path, [ids["aberto"]], 101) is None
