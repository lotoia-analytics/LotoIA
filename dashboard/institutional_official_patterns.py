"""Painel da memória dos padrões oficiais e geração espalhada (ADR 052)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from lotoia.data.loader import load_draws
from lotoia.generation.spread_payload import build_spread_generation_payload
from lotoia.statistics.official_pattern_memory import (
    OfficialPatternMemory,
    learn_official_patterns,
    pattern_rows,
)

__all__ = [
    "build_spread_generation_payload",
    "cached_pattern_memory",
    "render_official_patterns_expander",
]


@st.cache_data(ttl=600, show_spinner=False)
def cached_pattern_memory(latest_contest_number: int | None) -> OfficialPatternMemory:
    # O número do último concurso faz parte da chave: resultado novo, memória nova.
    _ = latest_contest_number
    return learn_official_patterns(load_draws())


def render_official_patterns_expander(latest_contest_number: int | None) -> None:
    with st.expander("Memória dos padrões da Lotofácil", expanded=False):
        try:
            memory = cached_pattern_memory(latest_contest_number)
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
