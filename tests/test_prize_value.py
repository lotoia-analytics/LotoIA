"""Valor do prêmio: conta por cartão, valores guardados e preenchimento do que falta."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from itertools import combinations
from pathlib import Path

import pytest

from lotoia.database.contest_repository import ContestRepository
from lotoia.database.database import create_database
from lotoia.ingestion.caixa_api_client import CaixaApiClient, CaixaContestResult
from lotoia.operations.contest_prizes import PrizeFiller, load_contest_prizes
from lotoia.statistics.prize_value import card_prize, format_brl, parse_contest_prizes, total_prize

PRIZES = {11: 7.0, 12: 14.0, 13: 35.0, 14: 1658.19}
RATEIO = [{"faixa": 5, "valorPremio": 7.0}, {"faixa": 2, "valorPremio": 1658.19}, {"faixa": 1, "valorPremio": 0.0}]
NOW = datetime(2026, 12, 23, tzinfo=UTC)


@pytest.mark.parametrize(("size", "hits"), [(15, 11), (15, 14), (16, 12), (17, 13), (18, 14), (18, 10)])
def test_card_prize_is_the_sum_of_every_bet_inside_the_card(size: int, hits: int) -> None:
    drawn = set(range(1, 16))
    card = [*range(1, hits + 1), *range(16, 16 + size - hits)]
    expected = sum(PRIZES.get(len(drawn & set(bet)), 0) for bet in combinations(card, 15))
    assert card_prize(size, hits, PRIZES) == pytest.approx(expected)


def test_unknown_value_is_never_shown_as_zero() -> None:
    assert parse_contest_prizes({"listaRateioPremio": RATEIO}) == {11: 7.0, 14: 1658.19}
    assert card_prize(15, 15, PRIZES) is None
    assert card_prize(15, 11, {}) is None
    assert card_prize(15, 10, {}) == 0
    assert total_prize([7.0, None]) is None
    assert format_brl(None) == "a divulgar"
    assert format_brl(1665.19) == "R$ 1.665,19"
    assert parse_contest_prizes("isto não é json") == {}


def test_mirror_values_are_kept() -> None:
    payload = CaixaApiClient._from_mirror({"premiacoes": [{"descricao": "11 acertos", "faixa": 5, "valorPremio": 7.0}]})
    assert parse_contest_prizes(payload) == {11: 7.0}


class _Source:
    def __init__(self, numbers: list[int], rateio: list[dict] | None = None) -> None:
        self.numbers = numbers
        self.rateio = rateio or []
        self.calls: list[int] = []

    def fetch_contest(self, contest_number: int) -> CaixaContestResult:
        self.calls.append(contest_number)
        return CaixaContestResult(contest_number, "", self.numbers, "", {"listaRateioPremio": self.rateio})


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    path = tmp_path / "lotoia.db"
    create_database(path)
    repository = ContestRepository(path)
    repository.create_table()
    repository.save_contest(
        {
            "concurso": 3861,
            "data": "22/12/2026",
            "dezenas": [f"{n:02d}" for n in range(1, 16)],
            "metadata_json": {"source": "teste"},
        }
    )
    return path


def test_missing_values_are_filled_once_they_are_published(db_path: Path) -> None:
    source = _Source(list(range(1, 16)))
    filler = PrizeFiller(source, db_path)
    assert filler.run(NOW) == []
    assert load_contest_prizes(db_path, contests=[3861]) == {3861: {}}

    source.rateio = RATEIO
    assert filler.run(NOW + timedelta(minutes=10)) == [3861]
    assert load_contest_prizes(db_path, contests=[3861]) == {3861: {11: 7.0, 14: 1658.19}}
    repository = ContestRepository(db_path)
    for row in (repository.get_contest(3861), repository.get_official_history_contest(3861)):
        assert json.loads(row["metadata_json"])["source"] == "teste"

    filler.run(NOW + timedelta(minutes=20))
    assert source.calls == [3861, 3861]


def test_values_of_other_numbers_are_refused(db_path: Path) -> None:
    assert PrizeFiller(_Source(list(range(2, 17)), RATEIO), db_path).run(NOW) == []
    assert load_contest_prizes(db_path, contests=[3861]) == {3861: {}}


def test_recent_contest_is_retried_after_the_next_draw(db_path: Path) -> None:
    ContestRepository(db_path).save_contest(
        {"concurso": 3862, "data": "23/12/2026", "dezenas": [f"{n:02d}" for n in range(1, 16)]}
    )
    source = _Source(list(range(1, 16)), RATEIO)
    assert PrizeFiller(source, db_path).run(NOW) == [3862, 3861]
