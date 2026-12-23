"""Lote espalhado no formato em que os lotes são gravados (ADR 052)."""

from __future__ import annotations

from typing import Any

from lotoia.data.loader import load_draws
from lotoia.generation.spread_batch import (
    STRATEGY,
    generate_spread_batch,
    split_core,
)
from lotoia.statistics.official_pattern_memory import learn_official_patterns


def _format(numbers: list[int]) -> str:
    return " ".join(f"{number:02d}" for number in numbers)


def build_spread_generation_payload(
    *,
    requested_count: int,
    card_format: int,
    seed: int,
    target_contest: int | None = None,
) -> dict[str, Any]:
    """Gera o lote espalhado no formato que a gravação do painel espera."""
    # Lê os resultados a cada lote, para nunca usar uma memória desatualizada.
    memory = learn_official_patterns(load_draws(), before_contest=target_contest)
    batch = generate_spread_batch(
        memory, count=requested_count, card_size=card_format, seed=seed
    )
    games = []
    cores = split_core(batch, seed=seed)
    for card, (core, others) in zip(batch.cards, cores, strict=True):
        final_card = list(card.numbers)
        games.append(
            {
                "numbers": core,
                "core_numbers": core,
                "audited_reserve_numbers": others,
                "final_card_numbers": final_card,
                "display_core_numbers": _format(core),
                "display_audited_reserve_numbers": _format(others),
                "display_final_card_numbers": _format(final_card),
                "card_format": card_format,
                "selected_card_format": card_format,
                "quantidade_final": card_format,
                "generation_strategy": STRATEGY,
                "within_official_patterns": card.within_patterns,
            }
        )
    return {
        "games": games,
        "generation_path": STRATEGY,
        "spread_generation": {
            "strategy": STRATEGY,
            "seed": seed,
            "candidates": batch.candidates,
            "mean_overlap": round(batch.mean_overlap, 3),
            "max_overlap": batch.max_overlap,
            "games_within_patterns": sum(c.within_patterns for c in batch.cards),
            "pattern_memory": memory.trace(card_format),
        },
    }
