"""Painel da memória dos padrões oficiais e geração espalhada (ADR 052)."""

from __future__ import annotations

import os
from typing import Any

import pandas as pd
import streamlit as st

from lotoia.data.loader import load_draws
from lotoia.generation.spread_batch import (
    STRATEGY,
    generate_spread_batch,
    split_core,
)
from lotoia.statistics.official_pattern_memory import (
    OfficialPatternMemory,
    learn_official_patterns,
    pattern_rows,
)

ENV_SPREAD_GENERATION = "LOTOIA_SPREAD_GENERATION"


def is_spread_generation_enabled() -> bool:
    """Ligada por padrão. `LOTOIA_SPREAD_GENERATION=0` volta ao gerador anterior."""
    raw = os.getenv(ENV_SPREAD_GENERATION, "1").strip().lower()
    return raw not in {"0", "false", "no", "off"}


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


@st.cache_data(ttl=600, show_spinner=False)
def _cached_pattern_memory(latest_contest_number: int | None) -> OfficialPatternMemory:
    # O número do último concurso faz parte da chave: resultado novo, memória nova.
    _ = latest_contest_number
    return learn_official_patterns(load_draws())


def render_official_patterns_expander(latest_contest_number: int | None) -> None:
    with st.expander("Memória dos padrões da Lotofácil", expanded=False):
        try:
            memory = _cached_pattern_memory(latest_contest_number)
        except (RuntimeError, ValueError) as exc:
            st.warning(f"Memória dos padrões indisponível: {exc}")
            return
        st.write(
            f"Varredura de {memory.draws_count} concursos, "
            f"do {memory.first_contest} ao {memory.last_contest}. "
            "Os jogos são gerados dentro das faixas abaixo, "
            "ajustadas ao tamanho do cartão."
        )
        st.dataframe(
            pd.DataFrame(pattern_rows(memory)),
            hide_index=True,
            use_container_width=True,
        )
        st.caption(
            "A tabela mostra as faixas para cartões de 15 dezenas. Elas descrevem "
            "o comportamento normal dos sorteios e não preveem dezenas. O que "
            "aumenta a chance de ao menos um jogo premiar é espalhar os jogos."
        )
