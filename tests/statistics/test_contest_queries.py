import pytest

from lotoia.data.loader import load_draws_csv
from lotoia.models.draw import Draw
from lotoia.statistics.contest_queries import (
    ABOVE,
    EXPECTED,
    QUERY_LABELS,
    ContestHistory,
    parse_card,
    pattern_chance,
)
from lotoia.statistics.official_pattern_memory import (
    LABELS,
    REPEAT,
    SUM,
    learn_official_patterns,
)

FIRST = list(range(1, 16))
LAST = list(range(11, 26))


def _draw(contest: int, numbers: list[int]) -> Draw:
    return Draw(contest=contest, date="01/01/2026", numbers=numbers)


@pytest.fixture(scope="module")
def draws() -> list[Draw]:
    return load_draws_csv()


@pytest.fixture(scope="module")
def history(draws: list[Draw]) -> ContestHistory:
    return ContestHistory.build(draws)


def test_frequency_delay_and_streak() -> None:
    small = ContestHistory.build(
        [_draw(1, LAST), _draw(2, FIRST), _draw(3, FIRST), _draw(4, FIRST)]
    )
    stats = {s.number: s for s in small.number_stats(3)}
    assert (stats[1].count, stats[1].delay, stats[1].longest_streak) == (3, 0, 3)
    # A janela só tem 3 concursos, mas o atraso olha o histórico inteiro.
    assert (stats[25].count, stats[25].delay, stats[25].longest_delay) == (0, 3, 3)


def test_level_needs_more_than_common_variation() -> None:
    rows = [_draw(c, FIRST if c % 10 else LAST) for c in range(1, 101)]
    stats = {s.number: s for s in ContestHistory.build(rows).number_stats(100)}
    assert stats[1].level == ABOVE
    few = ContestHistory.build(rows[:2]).number_stats(1)
    assert {s.level for s in few} == {EXPECTED}


def test_cycle_closes_when_all_numbers_came_out() -> None:
    history = ContestHistory.build(
        [_draw(1, FIRST), _draw(2, FIRST), _draw(3, LAST), _draw(4, FIRST)]
    )
    closed, opened = history.cycles
    assert (closed.first_contest, closed.last_contest, closed.length) == (1, 3, 3)
    assert closed.missing == ()
    assert (opened.first_contest, opened.length) == (4, 1)
    assert opened.missing == tuple(range(16, 26))


def test_repeats_are_unknown_when_a_contest_is_missing() -> None:
    history = ContestHistory.build([_draw(1, FIRST), _draw(3, FIRST), _draw(4, LAST)])
    assert history.features[REPEAT].tolist() == [-1, -1, 5]
    assert [row.value for row in history.pattern_values(REPEAT, 3)] == [5]


def test_scoreboard_uses_the_generation_bands(
    draws: list[Draw], history: ContestHistory
) -> None:
    memory = learn_official_patterns(draws)
    checks = history.scoreboard(len(draws) - 1, memory)
    assert [check.key for check in checks] == list(LABELS)
    values = {check.key: check for check in checks}
    assert values[SUM].value == sum(draws[-1].numbers)
    assert (values[SUM].low, values[SUM].high) == memory.bands[15][SUM]
    # O primeiro concurso não tem anterior, então fica sem a repetição.
    assert REPEAT not in {check.key for check in history.scoreboard(0, memory)}


@pytest.mark.parametrize("key", list(QUERY_LABELS))
def test_pattern_values_cover_the_window(history: ContestHistory, key: str) -> None:
    rows = history.pattern_values(key, 300)
    assert sum(row.count for row in rows) == 300
    assert sum(row.share for row in rows) == pytest.approx(1)
    assert sum(pattern_chance(key, value) for value in range(276)) == pytest.approx(1)


def test_read_card_counts_past_prizes(
    draws: list[Draw], history: ContestHistory
) -> None:
    reading = history.read_card(draws[-1].numbers, learn_official_patterns(draws))
    expected = sum(
        len(set(draw.numbers) & set(draws[-1].numbers)) == 11 for draw in draws
    )
    assert reading.past_hits[11] == expected
    assert reading.past_hits[15] >= 1
    assert reading.prize_chance == pytest.approx(0.1125, abs=0.01)


def test_parse_card() -> None:
    assert parse_card("15-14, 13 12 11 10 9 8 7 6 5 4 3 2 01") == tuple(FIRST)
    for text, message in (
        ("1 2 3", "Informe de 15"),
        (" ".join(map(str, [*FIRST[:-1], 26])), "01 a 25"),
        (" ".join(map(str, [*FIRST, 1])), "repetida"),
    ):
        with pytest.raises(ValueError, match=message):
            parse_card(text)
