"""Consultas sobre os concursos oficiais: placar, frequência, atraso e ciclo.

Só descreve o que já saiu. Não prevê dezenas e não é usado na geração dos jogos.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cached_property
from math import comb, sqrt

import numpy as np

from lotoia.models.draw import Draw
from lotoia.statistics.lot_report import PRIZE_HITS, chance_prize_share
from lotoia.statistics.official_pattern_memory import (
    DRAW_SIZE,
    GROUPS,
    LABELS,
    MAX_CARD_SIZE,
    REPEAT,
    TOTAL_NUMBERS,
    OfficialPatternMemory,
    card_features,
    chance_distributions,
    to_matrix,
)

NUMBER_CHANCE = DRAW_SIZE / TOTAL_NUMBERS

# Padrões só de consulta: ficam fora do placar e das faixas usadas na geração.
QUERY_GROUPS: dict[str, tuple[str, tuple[int, ...]]] = {
    "multiplos_3": ("Múltiplos de 3", tuple(range(3, TOTAL_NUMBERS + 1, 3))),
    "fibonacci": ("Números de Fibonacci", (1, 2, 3, 5, 8, 13, 21)),
}
# Grupos que a tela realça no volante.
BOARD_GROUPS = {**GROUPS, **QUERY_GROUPS}
LINES = tuple(f"linha_{i}" for i in range(1, 6))
COLUMNS = tuple(f"coluna_{i}" for i in range(1, 6))
QUERY_LABELS = {**LABELS, **{key: label for key, (label, _) in QUERY_GROUPS.items()}}

ABOVE, EXPECTED, BELOW = "acima", "esperado", "abaixo"


@dataclass(frozen=True)
class PatternCheck:
    key: str
    label: str
    value: int
    low: int
    high: int

    @property
    def inside(self) -> bool:
        return self.low <= self.value <= self.high


@dataclass(frozen=True)
class NumberStats:
    number: int
    count: int
    share: float
    level: str
    delay: int
    longest_delay: int
    longest_streak: int


@dataclass(frozen=True)
class PatternValue:
    value: int
    count: int
    share: float
    chance: float
    last_contest: int
    delay: int


@dataclass(frozen=True)
class PositionStats:
    """Dezenas que já saíram em uma posição do sorteio em ordem crescente."""

    position: int
    top: tuple[tuple[int, float, float], ...]  # Dezena, parte dos concursos e acaso.
    lowest: int
    highest: int
    last: int


@dataclass(frozen=True)
class CycleLength:
    length: int
    count: int
    share: float
    chance: float
    last_contest: int


@dataclass(frozen=True)
class Cycle:
    """Concursos seguidos até as 25 dezenas saírem ao menos uma vez."""

    first_contest: int
    last_contest: int
    length: int
    missing: tuple[int, ...]


@dataclass(frozen=True)
class CardReading:
    numbers: tuple[int, ...]
    checks: tuple[PatternCheck, ...]
    prize_chance: float
    past_hits: dict[int, int]


@dataclass(frozen=True)
class ContestHistory:
    """Todos os concursos oficiais em ordem, com os padrões já medidos."""

    draws: tuple[Draw, ...]
    matrix: np.ndarray
    contests: np.ndarray

    @classmethod
    def build(cls, draws: Sequence[Draw]) -> ContestHistory:
        ordered = tuple(
            sorted(
                {draw.contest: draw for draw in draws}.values(),
                key=lambda draw: draw.contest,
            )
        )
        if not ordered:
            raise ValueError("Nenhum concurso oficial disponível.")
        return cls(
            draws=ordered,
            matrix=to_matrix([draw.numbers for draw in ordered]),
            contests=np.array([draw.contest for draw in ordered]),
        )

    @cached_property
    def features(self) -> dict[str, np.ndarray]:
        """Valor de cada padrão por concurso; -1 quando não dá para medir."""
        repeats = np.full(len(self.draws), -1)
        known = np.diff(self.contests) == 1
        repeats[1:][known] = (self.matrix[1:] * self.matrix[:-1]).sum(axis=1)[known]
        return {
            **card_features(self.matrix),
            REPEAT: repeats,
            **{
                key: self.matrix[:, [number - 1 for number in members]].sum(axis=1)
                for key, (_, members) in QUERY_GROUPS.items()
            },
        }

    @cached_property
    def cycles(self) -> tuple[Cycle, ...]:
        """Ciclos desde o primeiro concurso; só o último pode estar aberto."""
        cycles = []
        seen = np.zeros(TOTAL_NUMBERS, dtype=bool)
        start = 0
        for index, row in enumerate(self.matrix):
            seen |= row > 0
            if seen.all() or index == len(self.matrix) - 1:
                cycles.append(
                    Cycle(
                        first_contest=int(self.contests[start]),
                        last_contest=int(self.contests[index]),
                        length=index - start + 1,
                        missing=tuple(int(n) + 1 for n in np.flatnonzero(~seen)),
                    )
                )
                seen[:] = False
                start = index + 1
        return tuple(cycles)

    def cycle_lengths(self) -> list[CycleLength]:
        """Quantos ciclos fechados levaram cada número de concursos."""
        closed = [cycle for cycle in self.cycles if not cycle.missing]
        last = {cycle.length: cycle.last_contest for cycle in closed}
        return [
            CycleLength(
                length=length,
                count=count,
                share=count / len(closed),
                chance=cycle_chance(length),
                last_contest=last[length],
            )
            for length, count in sorted(Counter(c.length for c in closed).items())
        ]

    def position_stats(self, window: int, top: int = 3) -> list[PositionStats]:
        """As dezenas mais comuns em cada posição, do menor número ao maior."""
        ordered = np.array([sorted(draw.numbers) for draw in self.draws[-window:]])
        rows = []
        for index, column in enumerate(ordered.T, start=1):
            counts = Counter(column.tolist())
            common = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:top]
            rows.append(
                PositionStats(
                    position=index,
                    top=tuple(
                        (number, count / len(column), position_chance(index, number))
                        for number, count in common
                    ),
                    lowest=min(counts),
                    highest=max(counts),
                    last=int(column[-1]),
                )
            )
        return rows

    def group_shares(self, key: str, window: int) -> list[float]:
        """Parte dos concursos em que saíram 0, 1, 2... dezenas do grupo."""
        values = self.features[key][-window:]
        size = len(BOARD_GROUPS[key][1])
        return [float((values == value).mean()) for value in range(size + 1)]

    def position(self, contest: int) -> int | None:
        found = np.flatnonzero(self.contests == contest)
        return int(found[0]) if len(found) else None

    def scoreboard(
        self, position: int, memory: OfficialPatternMemory
    ) -> tuple[PatternCheck, ...]:
        """Padrões do concurso contra as faixas normais da memória."""
        values = {key: int(self.features[key][position]) for key in LABELS}
        return _checks(values, memory, DRAW_SIZE)

    def number_stats(self, window: int) -> list[NumberStats]:
        """Frequência na janela e atraso de cada dezena.

        O atraso atual olha o histórico inteiro; os maiores atraso e sequência
        são os da janela.
        """
        recent = self.matrix[-window:]
        margin = 1.96 * sqrt(NUMBER_CHANCE * (1 - NUMBER_CHANCE) / len(recent))
        stats = []
        for column in range(TOTAL_NUMBERS):
            hits = recent[:, column]
            share = float(hits.mean())
            level = EXPECTED
            if abs(share - NUMBER_CHANCE) > margin:
                level = ABOVE if share > NUMBER_CHANCE else BELOW
            stats.append(
                NumberStats(
                    number=column + 1,
                    count=int(hits.sum()),
                    share=share,
                    level=level,
                    delay=_delay(self.matrix[:, column] > 0),
                    longest_delay=_longest(hits == 0),
                    longest_streak=_longest(hits > 0),
                )
            )
        return stats

    def pattern_values(self, key: str, window: int) -> list[PatternValue]:
        """Quantas vezes cada valor do padrão saiu na janela, do mais comum."""
        values = self.features[key][-window:]
        contests = self.contests[-window:]
        measured = values >= 0
        total = int(measured.sum())
        rows = []
        for value, count in Counter(values[measured].tolist()).items():
            matches = values == value
            rows.append(
                PatternValue(
                    value=int(value),
                    count=count,
                    share=count / total,
                    chance=pattern_chance(key, int(value)),
                    last_contest=int(contests[matches][-1]),
                    delay=_delay(matches),
                )
            )
        return sorted(rows, key=lambda row: (-row.count, row.value))

    def read_card(
        self, numbers: Sequence[int], memory: OfficialPatternMemory
    ) -> CardReading:
        """Lê um cartão montado para o próximo concurso."""
        card = to_matrix([numbers])
        features = card_features(card, memory.last_numbers)
        hits = Counter((self.matrix @ card[0]).tolist())
        return CardReading(
            numbers=tuple(numbers),
            checks=_checks(
                {key: int(features[key][0]) for key in LABELS}, memory, len(numbers)
            ),
            prize_chance=chance_prize_share(len(numbers)),
            past_hits={
                value: hits.get(value, 0) for value in range(PRIZE_HITS, DRAW_SIZE + 1)
            },
        )


def _checks(
    values: dict[str, int], memory: OfficialPatternMemory, card_size: int
) -> tuple[PatternCheck, ...]:
    return tuple(
        PatternCheck(key, LABELS[key], values[key], *memory.bands[card_size][key])
        for key in LABELS
        if values[key] >= 0
    )


def _delay(hits: np.ndarray) -> int:
    """Concursos desde a última vez; o tamanho todo se nunca aconteceu."""
    found = np.flatnonzero(hits)
    return len(hits) - 1 - int(found[-1]) if len(found) else len(hits)


def _longest(flags: np.ndarray) -> int:
    longest = run = 0
    for flag in flags:
        run = run + 1 if flag else 0
        longest = max(longest, run)
    return longest


def pattern_chance(key: str, value: int) -> float:
    """Probabilidade do valor quando as 15 dezenas saem ao acaso."""
    if key in QUERY_GROUPS:
        size = len(QUERY_GROUPS[key][1])
        if value > size:
            return 0.0
        return (
            comb(size, value)
            * comb(TOTAL_NUMBERS - size, DRAW_SIZE - value)
            / comb(TOTAL_NUMBERS, DRAW_SIZE)
        )
    chances = chance_distributions()[key]
    return float(chances[value]) if value < len(chances) else 0.0


def position_chance(position: int, number: int) -> float:
    """Probabilidade de a dezena ser a de ordem `position` no sorteio."""
    return (
        comb(number - 1, position - 1)
        * comb(TOTAL_NUMBERS - number, DRAW_SIZE - position)
        / comb(TOTAL_NUMBERS, DRAW_SIZE)
    )


def cycle_chance(length: int) -> float:
    """Probabilidade de as 25 dezenas saírem em exatamente `length` concursos."""

    def closed_by(draws: int) -> float:
        total = comb(TOTAL_NUMBERS, DRAW_SIZE)
        return sum(
            (-1) ** absent
            * comb(TOTAL_NUMBERS, absent)
            * (comb(TOTAL_NUMBERS - absent, DRAW_SIZE) / total) ** draws
            for absent in range(TOTAL_NUMBERS - DRAW_SIZE + 1)
        )

    return closed_by(length) - closed_by(length - 1) if length > 1 else 0.0


def parse_card(text: str) -> tuple[int, ...]:
    """Lê as dezenas digitadas, separadas por qualquer coisa que não seja número."""
    numbers = [int(token) for token in re.findall(r"\d+", text)]
    outside = sorted({n for n in numbers if not 1 <= n <= TOTAL_NUMBERS})
    if outside:
        raise ValueError(
            "As dezenas vão de 01 a 25. Confira: " + ", ".join(map(str, outside)) + "."
        )
    repeated = sorted(n for n, count in Counter(numbers).items() if count > 1)
    if repeated:
        raise ValueError(
            "Dezena repetida: " + ", ".join(f"{n:02d}" for n in repeated) + "."
        )
    if not DRAW_SIZE <= len(numbers) <= MAX_CARD_SIZE:
        raise ValueError(
            f"Informe de {DRAW_SIZE} a {MAX_CARD_SIZE} dezenas. "
            f"Você informou {len(numbers)}."
        )
    return tuple(sorted(numbers))
