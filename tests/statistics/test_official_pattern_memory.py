import numpy as np
import pytest

from lotoia.data.loader import load_draws_csv
from lotoia.models.draw import Draw
from lotoia.statistics.official_pattern_memory import (
    GROUPS,
    LABELS,
    LONGEST_RUN,
    REPEAT,
    SUM,
    card_features,
    chance_distributions,
    learn_official_patterns,
    pattern_rows,
    to_matrix,
)


@pytest.fixture(scope="module")
def draws() -> list[Draw]:
    return load_draws_csv()


def test_features_of_a_known_card() -> None:
    card = [1, 2, 3, 4, 5, 6, 8, 10, 12, 14, 16, 18, 20, 22, 25]
    features = card_features(to_matrix([card]), previous=range(1, 16))
    assert features[SUM][0] == sum(card)
    assert features[LONGEST_RUN][0] == 6
    assert features["linha_1"][0] == 5
    assert features["coluna_5"][0] == 4
    assert features["pares"][0] == 11
    assert features[REPEAT][0] == 10


def test_groups_split_the_ticket() -> None:
    for prefix in ("linha", "coluna"):
        members = [n for k, (_, g) in GROUPS.items() if k.startswith(prefix) for n in g]
        assert sorted(members) == list(range(1, 26))
    assert len(GROUPS["moldura"][1]) == 16


def test_chance_is_exact() -> None:
    chance = chance_distributions()
    assert set(chance) == set(LABELS)
    for key, probabilities in chance.items():
        assert probabilities.min() >= 0, key
        assert probabilities.sum() == pytest.approx(1), key
    # 3.268.760 combinações; 01 a 05 completo em C(20,10) = 184.756 delas.
    assert chance["linha_1"][5] == pytest.approx(184756 / 3268760)
    assert np.arange(16) @ chance[REPEAT] == pytest.approx(9)
    assert np.arange(len(chance[SUM])) @ chance[SUM] == pytest.approx(195)
    # Só 11 cartões têm as 15 dezenas seguidas.
    assert chance[LONGEST_RUN][15] == pytest.approx(11 / 3268760)


def test_learns_from_every_official_draw(draws: list[Draw]) -> None:
    memory = learn_official_patterns(draws)
    assert memory.draws_count == len(draws)
    assert memory.last_contest == max(draw.contest for draw in draws)
    assert set(memory.bands) == set(range(15, 24))
    assert len(pattern_rows(memory)) == len(LABELS)
    for pattern in memory.patterns:
        assert pattern.observed_share >= 0.95, pattern.key


def test_past_target_does_not_see_the_future(draws: list[Draw]) -> None:
    ordered = sorted(draws, key=lambda draw: draw.contest)
    target = ordered[500].contest
    memory = learn_official_patterns(draws, before_contest=target)
    assert memory == learn_official_patterns(ordered[:500])
    assert memory.last_contest < target


def test_repetition_ignores_gaps_in_the_history() -> None:
    low, high = list(range(1, 16)), list(range(11, 26))
    # Números de concurso ímpares: nenhum par é consecutivo, menos o último.
    draws = [
        Draw(contest=2 * i + 1, numbers=low if i % 2 else high) for i in range(120)
    ]
    draws.append(Draw(contest=draws[-1].contest + 1, numbers=draws[-1].numbers))
    assert learn_official_patterns(draws).bands[15][REPEAT] == (15, 15)


def test_needs_enough_history(draws: list[Draw]) -> None:
    with pytest.raises(ValueError, match="pelo menos"):
        learn_official_patterns(draws[:50])
