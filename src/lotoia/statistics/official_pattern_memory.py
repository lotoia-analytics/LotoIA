"""Memória dos padrões oficiais da Lotofácil.

Varre todos os concursos oficiais e guarda, para cada padrão, a faixa em que
cerca de 95% dos sorteios caem. A geração usa essas faixas para manter os jogos
dentro do comportamento normal da loteria. A memória descreve o passado: não
prevê dezenas e não altera a Lei 15.

É calculada só dos resultados oficiais, nunca dos jogos gerados, e por isso se
atualiza sozinha a cada concurso novo.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from math import comb, erfc, sqrt
from typing import Any

import numpy as np

from lotoia.models.draw import Draw

MEMORY_VERSION = "official-patterns-v1"
TOTAL_NUMBERS = 25
DRAW_SIZE = 15
MAX_CARD_SIZE = 23
BAND_COVERAGE = 0.95
MIN_DRAWS = 100
COMPLETION_SEED = 20261222

REPEAT = "repetidas"
SUM = "soma"
LONGEST_RUN = "maior_sequencia"

_NUMBERS = np.arange(1, TOTAL_NUMBERS + 1)
_GRID = _NUMBERS.reshape(5, 5)
_FRAME = sorted({*_GRID[0], *_GRID[-1], *_GRID[:, 0], *_GRID[:, -1]})

# Padrões que contam quantas dezenas do cartão pertencem a um grupo.
GROUPS: dict[str, tuple[str, tuple[int, ...]]] = {
    "pares": ("Dezenas pares", tuple(range(2, 26, 2))),
    "primos": ("Números primos", (2, 3, 5, 7, 11, 13, 17, 19, 23)),
    "baixas": ("Dezenas de 01 a 12", tuple(range(1, 13))),
    "moldura": ("Dezenas na moldura do volante", tuple(int(n) for n in _FRAME)),
    **{
        f"linha_{i + 1}": (
            f"Dezenas de {row[0]:02d} a {row[-1]:02d}",
            tuple(int(n) for n in row),
        )
        for i, row in enumerate(_GRID)
    },
    **{
        f"coluna_{i + 1}": (
            "Dezenas " + ", ".join(f"{n:02d}" for n in column),
            tuple(int(n) for n in column),
        )
        for i, column in enumerate(_GRID.T)
    },
}

LABELS: dict[str, str] = {
    REPEAT: "Dezenas repetidas do concurso anterior",
    SUM: "Soma das dezenas",
    LONGEST_RUN: "Maior sequência de dezenas seguidas",
    **{key: label for key, (label, _) in GROUPS.items()},
}


@dataclass(frozen=True)
class Pattern:
    """Um padrão observado nos sorteios oficiais, comparado com o acaso."""

    key: str
    label: str
    low: int
    high: int
    observed_mean: float
    chance_mean: float
    observed_share: float
    chance_share: float
    differs_from_chance: bool


@dataclass(frozen=True)
class OfficialPatternMemory:
    """Padrões aprendidos de todos os concursos oficiais até `last_contest`."""

    draws_count: int
    first_contest: int
    last_contest: int
    last_numbers: tuple[int, ...]
    patterns: tuple[Pattern, ...]
    number_share: dict[int, float]
    bands: dict[int, dict[str, tuple[int, int]]]

    def fits(self, cards: np.ndarray, card_size: int) -> np.ndarray:
        """Diz, por cartão, se todos os padrões estão dentro das faixas."""
        features = card_features(cards, self.last_numbers)
        ok = np.ones(len(cards), dtype=bool)
        for key, (low, high) in self.bands[card_size].items():
            ok &= (features[key] >= low) & (features[key] <= high)
        return ok

    def trace(self, card_size: int) -> dict[str, Any]:
        """Resumo gravado com o lote, para saber de onde vieram as faixas."""
        return {
            "version": MEMORY_VERSION,
            "draws_count": self.draws_count,
            "first_contest": self.first_contest,
            "last_contest": self.last_contest,
            "band_coverage": BAND_COVERAGE,
            "bands": {k: list(v) for k, v in self.bands[card_size].items()},
        }


def to_matrix(cards: Sequence[Sequence[int]]) -> np.ndarray:
    """Converte cartões em uma matriz de 0 e 1, uma coluna por dezena."""
    matrix = np.zeros((len(cards), TOTAL_NUMBERS), dtype=np.int16)
    for row, numbers in enumerate(cards):
        matrix[row, [int(number) - 1 for number in numbers]] = 1
    return matrix


def card_features(
    cards: np.ndarray, previous: Sequence[int] | None = None
) -> dict[str, np.ndarray]:
    """Mede os padrões de cada cartão (matriz de 0 e 1)."""
    run = np.zeros(len(cards), dtype=np.int16)
    longest = run.copy()
    for column in range(TOTAL_NUMBERS):
        run = (run + 1) * cards[:, column]
        longest = np.maximum(longest, run)
    features = {
        SUM: cards @ _NUMBERS,
        LONGEST_RUN: longest,
        **{
            key: cards[:, [number - 1 for number in members]].sum(axis=1)
            for key, (_, members) in GROUPS.items()
        },
    }
    if previous is not None:
        features[REPEAT] = cards[:, [number - 1 for number in previous]].sum(axis=1)
    return features


@lru_cache(maxsize=1)
def chance_distributions() -> dict[str, np.ndarray]:
    """Probabilidade exata de cada valor quando as 15 dezenas são sorteadas."""
    total = comb(TOTAL_NUMBERS, DRAW_SIZE)

    def group(size: int) -> np.ndarray:
        others = TOTAL_NUMBERS - size
        return np.array(
            [
                comb(size, hits) * comb(others, DRAW_SIZE - hits) / total
                for hits in range(min(size, DRAW_SIZE) + 1)
            ]
        )

    # sums[q][s]: quantos conjuntos de q dezenas somam s.
    top = sum(range(TOTAL_NUMBERS - DRAW_SIZE + 1, TOTAL_NUMBERS + 1))
    sums = [[0] * (top + 1) for _ in range(DRAW_SIZE + 1)]
    sums[0][0] = 1
    for number in range(1, TOTAL_NUMBERS + 1):
        for size in range(DRAW_SIZE, 0, -1):
            for value in range(top, number - 1, -1):
                sums[size][value] += sums[size - 1][value - number]

    # Os 10 números ausentes formam 11 espaços; cada um recebe até `limit` dezenas.
    gaps = TOTAL_NUMBERS - DRAW_SIZE + 1

    def runs_up_to(limit: int) -> int:
        return sum(
            (-1) ** j
            * comb(gaps, j)
            * comb(DRAW_SIZE - j * (limit + 1) + gaps - 1, gaps - 1)
            for j in range(DRAW_SIZE // (limit + 1) + 1)
        )

    runs = [0] + [
        runs_up_to(limit) - runs_up_to(limit - 1) for limit in range(1, DRAW_SIZE + 1)
    ]
    return {
        REPEAT: group(DRAW_SIZE),
        SUM: np.array(sums[DRAW_SIZE], dtype=float) / total,
        LONGEST_RUN: np.array(runs, dtype=float) / total,
        **{key: group(len(members)) for key, (_, members) in GROUPS.items()},
    }


def _chi_square_p_value(counts: np.ndarray, chance: np.ndarray) -> float:
    """Qui-quadrado de aderência, juntando valores com menos de 5 esperados."""
    expected = chance * counts.sum()
    bins: list[list[float]] = []
    seen, wanted = 0.0, 0.0
    for count, value in zip(counts, expected, strict=True):
        seen, wanted = seen + count, wanted + value
        if wanted >= 5:
            bins.append([seen, wanted])
            seen, wanted = 0.0, 0.0
    if len(bins) < 2:
        return 1.0
    bins[-1][0] += seen
    bins[-1][1] += wanted
    statistic = sum((seen - wanted) ** 2 / wanted for seen, wanted in bins)
    freedom = len(bins) - 1
    # Aproximação de Wilson-Hilferty, que dispensa uma biblioteca só para isto.
    spread = 2 / (9 * freedom)
    z = ((statistic / freedom) ** (1 / 3) - (1 - spread)) / sqrt(spread)
    return 0.5 * erfc(z / sqrt(2))


def _band(values: np.ndarray) -> tuple[int, int]:
    tail = (1 - BAND_COVERAGE) / 2
    low = np.quantile(values, tail, method="inverted_cdf")
    high = np.quantile(values, 1 - tail, method="inverted_cdf")
    return int(low), int(high)


def _completed(draws: np.ndarray, card_size: int) -> np.ndarray:
    """Completa cada sorteio com dezenas ao acaso até o tamanho do cartão."""
    if card_size == DRAW_SIZE:
        return draws
    order = np.random.default_rng(COMPLETION_SEED).random(draws.shape) + 2 * draws
    ranks = (-order).argsort(axis=1).argsort(axis=1)
    return (ranks < card_size).astype(np.int16)


def _repeats(cards: np.ndarray, draws: np.ndarray, contests: np.ndarray) -> np.ndarray:
    """Repetição do concurso anterior, só entre concursos de números seguidos."""
    repeats = (cards[1:] * draws[:-1]).sum(axis=1)
    return repeats[np.diff(contests) == 1]


def learn_official_patterns(
    draws: Sequence[Draw], *, before_contest: int | None = None
) -> OfficialPatternMemory:
    """Varre todos os concursos e aprende os padrões.

    `before_contest` corta a leitura antes do concurso alvo. Assim um lote gerado
    para um concurso passado não enxerga o resultado dele.
    """
    history = sorted(
        {
            draw.contest: draw
            for draw in draws
            if before_contest is None or draw.contest < before_contest
        }.values(),
        key=lambda draw: draw.contest,
    )
    if len(history) < MIN_DRAWS:
        raise ValueError(
            f"A memória precisa de pelo menos {MIN_DRAWS} concursos oficiais; "
            f"encontrados {len(history)}."
        )
    matrix = to_matrix([draw.numbers for draw in history])
    contests = np.array([draw.contest for draw in history])

    bands: dict[int, dict[str, tuple[int, int]]] = {}
    for card_size in range(DRAW_SIZE, MAX_CARD_SIZE + 1):
        cards = _completed(matrix, card_size)
        values = card_features(cards)
        values[REPEAT] = _repeats(cards, matrix, contests)
        bands[card_size] = {key: _band(values[key]) for key in LABELS}

    observed = card_features(matrix)
    observed[REPEAT] = _repeats(matrix, matrix, contests)
    chance = chance_distributions()
    patterns = []
    for key, label in LABELS.items():
        low, high = bands[DRAW_SIZE][key]
        values, expected = observed[key], chance[key]
        p_value = _chi_square_p_value(
            np.bincount(values, minlength=len(expected)), expected
        )
        patterns.append(
            Pattern(
                key=key,
                label=label,
                low=low,
                high=high,
                observed_mean=float(values.mean()),
                chance_mean=float(np.arange(len(expected)) @ expected),
                observed_share=float(((values >= low) & (values <= high)).mean()),
                chance_share=float(expected[low : high + 1].sum()),
                # Bonferroni: são vários padrões testados ao mesmo tempo.
                differs_from_chance=p_value < 0.05 / len(LABELS),
            )
        )
    share = matrix.mean(axis=0)
    return OfficialPatternMemory(
        draws_count=len(history),
        first_contest=int(contests[0]),
        last_contest=int(contests[-1]),
        last_numbers=tuple(history[-1].numbers),
        patterns=tuple(patterns),
        number_share={int(n): float(share[n - 1]) for n in _NUMBERS},
        bands=bands,
    )


def pattern_rows(memory: OfficialPatternMemory) -> list[Mapping[str, str]]:
    """Linhas prontas para a tabela do painel."""

    def percent(value: float) -> str:
        return f"{100 * value:.1f}%".replace(".", ",")

    def mean(value: float) -> str:
        return f"{value:.2f}".replace(".", ",")

    return [
        {
            "Padrão": pattern.label,
            "Faixa normal": f"{pattern.low} a {pattern.high}",
            "Média nos concursos": mean(pattern.observed_mean),
            "Média esperada ao acaso": mean(pattern.chance_mean),
            "Concursos dentro da faixa": percent(pattern.observed_share),
            "Esperado ao acaso": percent(pattern.chance_share),
            "Diferente do acaso": "Sim, pouco"
            if pattern.differs_from_chance
            else "Não",
        }
        for pattern in memory.patterns
    ]
