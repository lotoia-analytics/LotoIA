from __future__ import annotations

from datetime import UTC, datetime

from dashboard.institutional_home import (
    hero_html,
    latest_result,
    prized_cards_html,
    result_headline,
    waiting_lots,
    waiting_message,
)
from lotoia.operations.lot_cards import LotCards, LotCheck

NOW = datetime(2026, 12, 22, tzinfo=UTC)
DRAWN = tuple(range(1, 16))

PRIZES = {11: 7.0, 12: 14.0}

def _card(hits: int) -> tuple[int, ...]:
    """Cartão de 15 dezenas com esse número de acertos contra DRAWN."""
    return tuple(range(1, hits + 1)) + tuple(range(16, 31 - hits))


def _lot(lot_id: int, hits: tuple[int, ...], target: int | None = 100) -> LotCards:
    return LotCards(lot_id, NOW, target, True, tuple(_card(h) for h in hits))


def _check(lot_id: int, contest: int, hits: tuple[int, ...]) -> LotCheck:
    return LotCheck(lot_id, contest, NOW, hits)


def test_latest_result_joins_only_the_lots_of_the_newest_contest() -> None:
    lots = [_lot(3, (11, 9)), _lot(2, (13, 11)), _lot(1, (14,))]
    checks = {
        3: _check(3, 100, (11, 9)),
        2: _check(2, 100, (13, 11)),
        1: _check(1, 99, (14,)),
    }
    result = latest_result(lots, checks)
    assert result is not None
    assert (result.contest, result.lots, result.cards) == (100, 2, 4)
    assert [(c.lot_id, c.card, c.hits) for c in result.prized] == [
        (2, 1, 13),
        (3, 1, 11),
        (2, 2, 11),
    ]
    assert result_headline(result) == "3 cartões premiados. O melhor fez 13 acertos."


def test_headline_without_prize_and_without_checks() -> None:
    assert latest_result([], {}) is None
    assert result_headline(None) == "Nenhum lote conferido ainda."
    result = latest_result([_lot(1, (10,))], {1: _check(1, 100, (10,))})
    assert result_headline(result) == "Nenhum cartão premiado."
    assert "lotoia-hero-chart" not in hero_html(result, DRAWN, 100, PRIZES)
    one = latest_result([_lot(1, (11,))], {1: _check(1, 100, (11,))})
    assert result_headline(one) == "1 cartão premiado, com 11 acertos."


def test_prized_card_marks_exactly_the_drawn_numbers() -> None:
    result = latest_result([_lot(1, (12, 8))], {1: _check(1, 100, (12, 8))})
    assert result is not None
    html = prized_cards_html(result, DRAWN, PRIZES)
    assert html.count("lotoia-ball-hit") == 12
    assert html.count("lotoia-prized") == 1
    assert "R$ 14,00" in html


def test_hero_sums_the_prizes_and_never_shows_an_unknown_value_as_zero() -> None:
    result = latest_result([_lot(1, (12, 11, 9))], {1: _check(1, 100, (12, 11, 9))})
    assert "Valor do prêmio: R$ 21,00" in hero_html(result, DRAWN, 100, PRIZES)
    assert "Valor do prêmio a divulgar" in hero_html(result, DRAWN, 100, {})
    nothing = latest_result([_lot(1, (9,))], {1: _check(1, 100, (9,))})
    assert "Valor do prêmio" not in hero_html(nothing, DRAWN, 100, PRIZES)


def test_hero_shows_newer_official_contest_only_when_it_differs() -> None:
    result = latest_result([_lot(1, (11,))], {1: _check(1, 100, (11,))})
    assert "Último concurso oficial" not in hero_html(result, DRAWN, 100, PRIZES)
    assert "Último concurso oficial: 101" in hero_html(result, DRAWN, 101, PRIZES)


def test_waiting_lots_and_their_message() -> None:
    lots = [_lot(3, (11,), 101), _lot(2, (11,)), _lot(1, (11,))]
    waiting = waiting_lots(lots, {2: _check(2, 100, (11,))}, {3, 2})
    assert [lot.lot_id for lot in waiting] == [3]
    assert waiting_message(waiting, 100)[0] == "Lote 3 espera o concurso 101"
    assert waiting_message(waiting, 101)[0] == "Lote 3 já pode ser conferido"
    assert waiting_message(lots, 100)[0] == "3 lotes a conferir"
    assert waiting_message([], 100)[0] == "Nenhum lote a conferir"
