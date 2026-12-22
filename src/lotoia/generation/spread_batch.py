"""Lote de jogos espalhados, dentro dos padrões oficiais (ADR 052).

Sorteia cartões que respeitam a memória dos padrões e escolhe os que menos se
repetem entre si. Isso aumenta a chance de ao menos um jogo do lote premiar. A
chance de cada jogo e o retorno médio continuam iguais aos do acaso.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from itertools import combinations, islice
from math import comb

import numpy as np

from lotoia.statistics.official_pattern_memory import (
    DRAW_SIZE,
    MAX_CARD_SIZE,
    TOTAL_NUMBERS,
    OfficialPatternMemory,
    to_matrix,
)

STRATEGY = "SPREAD_WITHIN_OFFICIAL_PATTERNS"
CANDIDATES_PER_GAME = 20
MIN_CANDIDATES = 400
MAX_CANDIDATES = 4000
SAMPLE_SIZE = 4000
MAX_SAMPLES = 40
# Até este total de combinações, lista todas em vez de sortear.
ENUMERATION_LIMIT = 15_000


@dataclass(frozen=True)
class SpreadCard:
    numbers: tuple[int, ...]
    within_patterns: bool


@dataclass(frozen=True)
class SpreadBatch:
    cards: tuple[SpreadCard, ...]
    candidates: int
    mean_overlap: float
    max_overlap: int


def _candidates(
    memory: OfficialPatternMemory,
    card_size: int,
    wanted: int,
    minimum: int,
    rng: np.random.Generator,
) -> tuple[np.ndarray, np.ndarray]:
    """Cartões distintos e, ao lado, quais estão dentro dos padrões."""
    if comb(TOTAL_NUMBERS, card_size) <= ENUMERATION_LIMIT:
        every = to_matrix(list(combinations(range(1, TOTAL_NUMBERS + 1), card_size)))
        rng.shuffle(every)
        inside = memory.fits(every, card_size)
        inside_cards, outside_cards = every[inside][:wanted], every[~inside]
    else:
        found: dict[bytes, np.ndarray] = {}
        spare: dict[bytes, np.ndarray] = {}
        for _ in range(MAX_SAMPLES):
            ranks = (
                rng.random((SAMPLE_SIZE, TOTAL_NUMBERS)).argsort(axis=1).argsort(axis=1)
            )
            sample = (ranks < card_size).astype(np.int16)
            for card, fits in zip(sample, memory.fits(sample, card_size), strict=True):
                (found if fits else spare).setdefault(card.tobytes(), card)
            if len(found) >= wanted:
                break
        inside_cards = _stack(islice(found.values(), wanted))
        outside_cards = _stack(spare.values())
    missing = max(0, minimum - len(inside_cards))
    outside_cards = outside_cards[:missing]
    cards = np.concatenate([inside_cards, outside_cards])
    fits = np.arange(len(cards)) < len(inside_cards)
    return cards, fits


def _stack(cards: Iterable[np.ndarray]) -> np.ndarray:
    rows = list(cards)
    return np.stack(rows) if rows else np.zeros((0, TOTAL_NUMBERS), dtype=np.int16)


def _pick_spread(cards: np.ndarray, count: int) -> list[int]:
    """Escolhe um a um o cartão que menos se repete com os já escolhidos.

    O cubo pesa mais as sobreposições grandes, que fazem dois jogos acertarem
    ou errarem juntos.
    """
    cards = cards.astype(np.float64)
    chosen = [0]
    cost = np.zeros(len(cards))
    while len(chosen) < count:
        cost += (cards @ cards[chosen[-1]]) ** 3
        cost[chosen[-1]] = np.inf
        chosen.append(int(cost.argmin()))
    return chosen


def generate_spread_batch(
    memory: OfficialPatternMemory, *, count: int, card_size: int, seed: int
) -> SpreadBatch:
    """Gera até `count` cartões distintos de `card_size` dezenas.

    Só usa cartões fora dos padrões quando não existem cartões suficientes dentro
    deles. Devolve menos do que o pedido apenas se as combinações acabarem.
    """
    if not DRAW_SIZE <= card_size <= MAX_CARD_SIZE:
        raise ValueError(
            f"Cartão de {card_size} dezenas fora do intervalo "
            f"{DRAW_SIZE} a {MAX_CARD_SIZE}."
        )
    if count < 1:
        raise ValueError("Informe pelo menos 1 jogo.")
    wanted = max(
        count, min(MAX_CANDIDATES, max(MIN_CANDIDATES, CANDIDATES_PER_GAME * count))
    )
    rng = np.random.default_rng(seed)
    cards, inside = _candidates(memory, card_size, wanted, count, rng)
    # Com cartões de fora completando o lote, todos os candidatos são usados.
    chosen = _pick_spread(cards, min(count, len(cards)))
    picked = cards[chosen]
    overlaps = (picked @ picked.T)[np.triu_indices(len(picked), 1)]
    return SpreadBatch(
        cards=tuple(
            SpreadCard(
                numbers=tuple(int(n) + 1 for n in np.flatnonzero(cards[index])),
                within_patterns=bool(inside[index]),
            )
            for index in chosen
        ),
        candidates=len(cards),
        mean_overlap=float(overlaps.mean()) if len(overlaps) else 0.0,
        max_overlap=int(overlaps.max()) if len(overlaps) else 0,
    )


def split_core(batch: SpreadBatch, *, seed: int) -> list[tuple[list[int], list[int]]]:
    """Separa cada cartão em 15 dezenas de núcleo e as demais.

    O registro do CORE_002 exige um núcleo de 15 dezenas, sem repetir no lote. A
    divisão é só de registro: o jogo é o cartão inteiro.
    """
    rng = np.random.default_rng(seed)
    used: set[tuple[int, ...]] = set()
    result = []
    for card in batch.cards:
        while True:
            core = tuple(
                sorted(
                    int(n) for n in rng.choice(card.numbers, DRAW_SIZE, replace=False)
                )
            )
            if core not in used:
                break
        used.add(core)
        result.append((list(core), [n for n in card.numbers if n not in core]))
    return result
