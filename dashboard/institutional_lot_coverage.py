"""Cobertura de um lote e de todos, por tamanho de cartão — ADR 053."""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from dashboard.institutional_official_patterns import cached_pattern_memory
from lotoia.data.loader import load_draws
from lotoia.operations.generation_performance import load_generation_performance
from lotoia.operations.lot_cards import LotCards, load_lot_cards
from lotoia.statistics.lot_report import (
    PRIZE_HITS,
    LotReport,
    build_lot_report,
    chance_prize_share,
)
from lotoia.statistics.official_pattern_memory import (
    OfficialPatternMemory,
    learn_official_patterns,
)

GENERATOR_NAMES = {True: "Atual (espalhado)", False: "Anterior"}


def _decimal(value: float, places: int = 1) -> str:
    return f"{value:.{places}f}".replace(".", ",")


def best_prize(hits: Any) -> str:
    """O melhor acerto, só quando é prêmio."""
    value = int(hits or 0)
    return str(value) if value >= PRIZE_HITS else "—"


def percent(part: float, whole: float) -> str:
    return f"{_decimal(100 * part / whole)}%" if whole else "—"


@st.cache_data(ttl=60, show_spinner=False)
def cached_lots(_db_path: Any) -> list[LotCards]:
    return load_lot_cards(_db_path)


@st.cache_data(ttl=3600, show_spinner=False)
def _memory_before(contest: int) -> OfficialPatternMemory:
    return learn_official_patterns(load_draws(), before_contest=contest)


def performance_rows(db_path: Any) -> list[dict[str, Any]]:
    """Resultado das conferências ao lado do que o acaso daria."""
    return [
        {
            "Cartão": f"{row.card_size} dezenas",
            "Gerador": GENERATOR_NAMES[row.spread],
            "Lotes": row.lots,
            "Premiados": f"{row.prized_cards} de {row.cards}",
            "Taxa de prêmio": percent(row.prized_cards, row.cards),
            "Taxa ao acaso": percent(chance_prize_share(row.card_size), 1),
            "Melhor prêmio": best_prize(row.best_hits),
        }
        for row in load_generation_performance(db_path)
    ]


@st.cache_data(ttl=60, show_spinner=False)
def _cached_performance(_db_path: Any) -> list[dict[str, Any]]:
    return performance_rows(_db_path)


def render_performance_table(db_path: Any) -> None:
    st.markdown("##### Cartões premiados por tamanho de cartão")
    rows = _cached_performance(db_path)
    if not rows:
        st.info("Ainda não há lotes conferidos.")
        return
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
    st.caption(
        "Compare cada linha com a coluna do acaso, não com outro tamanho de cartão. "
        "Com poucos lotes, diferenças grandes podem ser só sorte."
    )


def _render_report(report: LotReport) -> None:
    columns = st.columns(4)
    columns[0].metric("Cartões", report.cards)
    columns[1].metric(
        "Dentro de todos os padrões", percent(report.inside_all, report.cards)
    )
    columns[2].metric(
        "Dezenas em comum entre cartões",
        _decimal(report.mean_overlap) if report.cards > 1 else "—",
        help=(
            f"Média entre cada par de cartões. Ao acaso daria "
            f"{_decimal(report.chance_overlap)}. Quanto menor, mais espalhado."
        ),
    )
    columns[3].metric("Cartões repetidos", report.repeated_cards)

    st.markdown("##### Padrões")
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Padrão": row.label,
                    "Faixa normal": f"{row.low} a {row.high}",
                    "Nos cartões": f"{row.lowest} a {row.highest}",
                    "Cartões dentro": percent(row.inside, report.cards),
                }
                for row in report.patterns
            ]
        ),
        hide_index=True,
        use_container_width=True,
    )
    st.markdown("##### Em quantos cartões cada dezena aparece")
    st.bar_chart(
        pd.DataFrame(
            {
                "Dezena": [f"{number:02d}" for number in report.number_counts],
                "Cartões": list(report.number_counts.values()),
            }
        ).set_index("Dezena"),
        height=260,
    )
    missing = [f"{n:02d}" for n, count in report.number_counts.items() if not count]
    if missing:
        st.caption(f"Dezenas que não aparecem: {', '.join(missing)}.")


def lot_label(lot: LotCards) -> str:
    return (
        f"Lote {lot.lot_id}: {len(lot.cards)} cartões de {lot.card_size} dezenas, "
        f"{lot.created_at:%d/%m/%Y}"
    )


def _analyzable(lots: list[LotCards]) -> list[LotCards]:
    """Lotes em que todos os cartões têm o mesmo tamanho."""
    return [lot for lot in lots if len({len(card) for card in lot.cards}) == 1]


def render_lot_page(db_path: Any) -> None:
    """Leitura de um lote contra os padrões que valiam para o concurso dele."""
    lots = {lot.lot_id: lot for lot in _analyzable(cached_lots(db_path))}
    if not lots:
        st.info("Nenhum lote gravado. Gere um lote em Gerar Jogos.")
        return
    lot = lots[
        st.selectbox(
            "Lote",
            list(lots),
            format_func=lambda lot_id: lot_label(lots[lot_id]),
            key="structural_coverage_lot",
        )
    ]
    try:
        memory = (
            _memory_before(lot.target_contest)
            if lot.target_contest
            else cached_pattern_memory(None)
        )
        report = build_lot_report(memory, lot.cards)
    except (RuntimeError, ValueError) as exc:
        st.warning(f"Leitura indisponível: {exc}")
        return
    st.caption(
        f"Gerador: {GENERATOR_NAMES[lot.spread]}. Faixas aprendidas dos concursos "
        f"{memory.first_contest} a {memory.last_contest}, sem o concurso do lote."
    )
    _render_report(report)


def render_format_page(db_path: Any) -> None:
    """Todos os lotes juntos, separados por tamanho de cartão."""
    lots = _analyzable(cached_lots(db_path))
    sizes = sorted({lot.card_size for lot in lots})
    if not sizes:
        st.info("Nenhum lote gravado. Gere um lote em Gerar Jogos.")
        return
    choice = st.columns(2)
    size = choice[0].selectbox(
        "Tamanho do cartão",
        sizes,
        format_func=lambda value: f"{value} dezenas",
        key="format_coverage_size",
    )
    of_size = [lot for lot in lots if lot.card_size == size]
    generators = sorted({lot.spread for lot in of_size}, reverse=True)
    spread = choice[1].selectbox(
        "Gerador",
        generators,
        format_func=GENERATOR_NAMES.__getitem__,
        key=f"format_coverage_generator_{size}",
    )
    chosen = [lot for lot in of_size if lot.spread == spread]
    try:
        report = build_lot_report(
            cached_pattern_memory(None),
            [card for lot in chosen for card in lot.cards],
            include_repeats=False,
        )
    except (RuntimeError, ValueError) as exc:
        st.warning(f"Leitura indisponível: {exc}")
        return
    st.caption(
        f"{len(chosen)} lote(s) somado(s). A repetição do concurso anterior fica de "
        "fora aqui, porque cada lote mirou um concurso diferente."
    )
    _render_report(report)
