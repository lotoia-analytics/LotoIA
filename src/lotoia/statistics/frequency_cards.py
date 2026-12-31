"""Cartões montados direto da ordem das dezenas (mais saídas, menos saídas ou mais atrasadas).

É consulta, não geração oficial: a Lei 15 e o gerador do LotoIA não passam por aqui (ADR 057).
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from itertools import combinations

from lotoia.statistics.official_pattern_memory import DRAW_SIZE

# Dezenas além das necessárias que podem entrar nos cartões seguintes ao primeiro.
SPARE_NUMBERS = 3


def frequency_cards(
    scores: Mapping[int, int], count: int, *, fixed: Collection[int] = (), excluded: Collection[int] = ()
) -> list[tuple[int, ...]]:
    """O primeiro cartão tem as dezenas de maior nota; os seguintes, as próximas maiores somas."""
    keep, out = set(fixed), set(excluded)
    if keep & out:
        raise ValueError("A mesma dezena não pode ser fixa e ficar de fora.")
    if len(keep) > DRAW_SIZE:
        raise ValueError(f"Dá para fixar até {DRAW_SIZE} dezenas.")
    missing = DRAW_SIZE - len(keep)
    free = sorted((n for n in scores if n not in keep | out), key=lambda n: (-scores[n], n))
    if len(free) < missing:
        raise ValueError(f"Sobraram menos de {DRAW_SIZE} dezenas para montar o jogo.")
    ranked = sorted(
        combinations(free[: missing + SPARE_NUMBERS], missing),
        key=lambda card: -sum(scores[n] for n in card),
    )
    return [tuple(sorted(keep.union(card))) for card in ranked[:count]]
