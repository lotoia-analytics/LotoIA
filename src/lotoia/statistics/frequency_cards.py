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
    scores: Mapping[int, int],
    count: int,
    *,
    fixed: Collection[int] = (),
    excluded: Collection[int] = (),
    known: Collection[tuple[int, ...]] = (),
) -> list[tuple[int, ...]]:
    """O primeiro cartão tem as dezenas de maior nota; os seguintes, as próximas maiores somas.

    Pula os cartões de `known`. Devolve menos do que o pedido só quando as combinações acabam.
    """
    keep, out = set(fixed), set(excluded)
    if keep & out:
        raise ValueError("A mesma dezena não pode ser fixa e ficar de fora.")
    if len(keep) > DRAW_SIZE:
        raise ValueError(f"Dá para fixar até {DRAW_SIZE} dezenas.")
    missing = DRAW_SIZE - len(keep)
    free = sorted((n for n in scores if n not in keep | out), key=lambda n: (-scores[n], n))
    if len(free) < missing:
        raise ValueError(f"Sobraram menos de {DRAW_SIZE} dezenas para montar o jogo.")
    taken = set(known)
    for size in range(min(missing + SPARE_NUMBERS, len(free)), len(free) + 1):
        ranked = sorted(combinations(free[:size], missing), key=lambda card: -sum(scores[n] for n in card))
        cards = [card for card in (tuple(sorted(keep.union(rest))) for rest in ranked) if card not in taken]
        if len(cards) >= count:
            break
    return cards[:count]
