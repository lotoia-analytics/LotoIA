"""Leitura de um lote: padrões oficiais, espalhamento e uso das dezenas (ADR 053).

Descreve os cartões gerados. Não escolhe jogos e não prevê dezenas.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from math import comb

import numpy as np

from lotoia.statistics.official_pattern_memory import (
    DRAW_SIZE,
    LABELS,
    REPEAT,
    TOTAL_NUMBERS,
    OfficialPatternMemory,
    card_features,
    to_matrix,
)

PRIZE_HITS = 11


@dataclass(frozen=True)
class PatternReading:
    label: str
    low: int
    high: int
    lowest: int
    highest: int
    inside: int


@dataclass(frozen=True)
class LotReport:
    card_size: int
    cards: int
    inside_all: int
    patterns: tuple[PatternReading, ...]
    number_counts: dict[int, int]
    mean_overlap: float
    chance_overlap: float
    repeated_cards: int


def chance_mean_hits(card_size: int) -> float:
    """Média de acertos de um cartão qualquer deste tamanho."""
    return card_size * DRAW_SIZE / TOTAL_NUMBERS


def chance_prize_share(card_size: int) -> float:
    """Chance de um cartão qualquer deste tamanho fazer 11 ou mais acertos."""
    others = TOTAL_NUMBERS - card_size
    return sum(
        comb(card_size, hits) * comb(others, DRAW_SIZE - hits)
        for hits in range(PRIZE_HITS, DRAW_SIZE + 1)
    ) / comb(TOTAL_NUMBERS, DRAW_SIZE)


def build_lot_report(
    memory: OfficialPatternMemory,
    cards: Sequence[Sequence[int]],
    *,
    include_repeats: bool = True,
) -> LotReport:
    """Mede cartões do mesmo tamanho contra as faixas da memória.

    `include_repeats=False` deixa de fora a repetição do concurso anterior. Use
    quando os cartões foram feitos para concursos diferentes.
    """
    sizes = {len(set(card)) for card in cards}
    if len(sizes) != 1:
        raise ValueError("Informe cartões, todos do mesmo tamanho.")
    card_size = sizes.pop()
    if card_size not in memory.bands:
        raise ValueError(f"Não há faixas para cartões de {card_size} dezenas.")

    matrix = to_matrix(cards)
    features = card_features(matrix, memory.last_numbers if include_repeats else None)
    inside_all = np.ones(len(matrix), dtype=bool)
    readings = []
    for key, label in LABELS.items():
        if key == REPEAT and not include_repeats:
            continue
        low, high = memory.bands[card_size][key]
        values = features[key]
        inside = (values >= low) & (values <= high)
        inside_all &= inside
        readings.append(
            PatternReading(
                label=label,
                low=low,
                high=high,
                lowest=int(values.min()),
                highest=int(values.max()),
                inside=int(inside.sum()),
            )
        )
    overlaps = (matrix @ matrix.T)[np.triu_indices(len(matrix), 1)]
    counts = matrix.sum(axis=0)
    return LotReport(
        card_size=card_size,
        cards=len(matrix),
        inside_all=int(inside_all.sum()),
        patterns=tuple(readings),
        number_counts={n + 1: int(counts[n]) for n in range(TOTAL_NUMBERS)},
        mean_overlap=float(overlaps.mean()) if len(overlaps) else 0.0,
        chance_overlap=card_size**2 / TOTAL_NUMBERS,
        repeated_cards=len(matrix) - len(np.unique(matrix, axis=0)),
    )
