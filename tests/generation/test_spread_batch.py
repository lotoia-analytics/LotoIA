import numpy as np
import pytest

from lotoia.data.loader import load_draws_csv
from lotoia.generation.spread_batch import generate_spread_batch, split_core
from lotoia.statistics.official_pattern_memory import (
    OfficialPatternMemory,
    learn_official_patterns,
    to_matrix,
)


@pytest.fixture(scope="module")
def memory() -> OfficialPatternMemory:
    return learn_official_patterns(load_draws_csv())


@pytest.mark.parametrize("card_size", range(15, 24))
def test_batch_is_distinct_and_within_patterns(
    memory: OfficialPatternMemory, card_size: int
) -> None:
    batch = generate_spread_batch(memory, count=30, card_size=card_size, seed=3)
    cards = [card.numbers for card in batch.cards]
    assert len(set(cards)) == 30
    assert all(len(set(card)) == card_size for card in cards)
    assert all(card.within_patterns for card in batch.cards)
    assert memory.fits(to_matrix(cards), card_size).all()


def test_batch_overlaps_less_than_chance(memory: OfficialPatternMemory) -> None:
    overlaps = [
        generate_spread_batch(memory, count=20, card_size=15, seed=seed).mean_overlap
        for seed in range(10)
    ]
    # Dois cartões ao acaso têm 9 dezenas em comum, em média.
    assert np.mean(overlaps) < 8.8


def test_same_seed_repeats_the_batch(memory: OfficialPatternMemory) -> None:
    first = generate_spread_batch(memory, count=10, card_size=16, seed=8)
    assert first == generate_spread_batch(memory, count=10, card_size=16, seed=8)
    assert first != generate_spread_batch(memory, count=10, card_size=16, seed=9)


def test_completes_outside_patterns_only_when_they_run_out(
    memory: OfficialPatternMemory,
) -> None:
    batch = generate_spread_batch(memory, count=300, card_size=23, seed=1)
    assert len({card.numbers for card in batch.cards}) == 300
    inside = sum(card.within_patterns for card in batch.cards)
    assert inside == batch.candidates - (300 - inside) < 300
    # Só existem 300 cartões de 23 dezenas.
    assert (
        len(generate_spread_batch(memory, count=400, card_size=23, seed=1).cards) == 300
    )


def test_core_is_part_of_the_card(memory: OfficialPatternMemory) -> None:
    batch = generate_spread_batch(memory, count=100, card_size=20, seed=5)
    parts = split_core(batch, seed=5)
    assert len({tuple(core) for core, _ in parts}) == 100
    for card, (core, others) in zip(batch.cards, parts, strict=True):
        assert len(core) == 15
        assert sorted(core + others) == list(card.numbers)


@pytest.mark.parametrize("card_size", [14, 24])
def test_rejects_unsupported_card_size(
    memory: OfficialPatternMemory, card_size: int
) -> None:
    with pytest.raises(ValueError, match="intervalo"):
        generate_spread_batch(memory, count=5, card_size=card_size, seed=1)
