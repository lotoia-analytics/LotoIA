"""Grupos de dezenas que mais saíram juntos, de 2 a 15 dezenas."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import combinations
from math import comb

import numpy as np

from lotoia.models.draw import Draw
from lotoia.statistics.official_pattern_memory import DRAW_SIZE, TOTAL_NUMBERS

CHUNK = 128  # Concursos por vez: os grupos de 7 e 8 dezenas somam 25 milhões e não cabem juntos na memória.


@dataclass(frozen=True)
class NumberGroup:
    numbers: tuple[int, ...]
    contests: tuple[int, ...]


@dataclass(frozen=True)
class GroupRanking:
    groups: tuple[NumberGroup, ...]
    best: int  # Vezes que o grupo mais repetido saiu.
    tied: int  # Quantos grupos chegaram a esse número.


def _group_at(rank: int, size: int) -> tuple[int, ...]:
    """O grupo que ocupa uma posição na numeração combinatória."""
    numbers = []
    for place in range(size, 0, -1):
        number = place - 1
        while comb(number + 1, place) <= rank:
            number += 1
        rank -= comb(number, place)
        numbers.append(number + 1)
    return tuple(reversed(numbers))


def rank_groups(draws: Sequence[Draw], size: int, limit: int) -> GroupRanking:
    """Conta todos os grupos de `size` dezenas; empates saem na ordem das dezenas."""
    if not 2 <= size <= DRAW_SIZE:
        raise ValueError(f"Cada concurso sorteia {DRAW_SIZE} dezenas; pergunte por grupos de 2 a {DRAW_SIZE}.")
    if not draws:
        return GroupRanking((), 0, 0)
    drawn = np.array([sorted(draw.numbers) for draw in draws], dtype=np.int64) - 1
    picks = np.array(list(combinations(range(DRAW_SIZE), size)))
    weights = np.array([[comb(n, place + 1) for place in range(size)] for n in range(TOTAL_NUMBERS)], dtype=np.int32)
    counts = np.zeros(comb(TOTAL_NUMBERS, size), dtype=np.int32)
    for start in range(0, len(drawn), CHUNK):
        block = drawn[start : start + CHUNK]
        ranks = np.zeros((len(block), len(picks)), dtype=np.int32)
        for place in range(size):
            ranks += weights[block[:, picks[:, place]], place]
        np.add.at(counts, ranks.ravel(), 1)
    best = int(counts.max())
    limit = min(limit, int(np.count_nonzero(counts)))
    lowest = int(np.partition(counts, -limit)[-limit])
    # Só os que passam do corte e, dos empatados nele, os primeiros: nunca milhares de grupos.
    above = np.flatnonzero(counts > lowest)
    level = np.flatnonzero(counts == lowest)
    level = sorted((_group_at(int(rank), size) for rank in level[:5000]))[: limit - len(above)]
    chosen = sorted(
        [*((int(counts[rank]), _group_at(int(rank), size)) for rank in above), *((lowest, group) for group in level)],
        key=lambda item: (-item[0], item[1]),
    )
    sets = [(draw.contest, set(draw.numbers)) for draw in draws]
    return GroupRanking(
        groups=tuple(
            NumberGroup(group, tuple(contest for contest, numbers in sets if numbers.issuperset(group)))
            for _, group in chosen
        ),
        best=best,
        tied=int(np.count_nonzero(counts == best)),
    )
