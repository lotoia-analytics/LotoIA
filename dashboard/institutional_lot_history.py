"""Histórico Analítico (lotes a conferir) e Histórico Institucional (todos) — ADR 053."""

from __future__ import annotations

from collections.abc import Collection
from typing import Any

import pandas as pd
import streamlit as st

from dashboard.institutional_lot_coverage import (
    GENERATOR_NAMES,
    cached_lots,
    lot_label,
    percent,
)
from lotoia.operations.lot_cards import LotCards, LotCheck, load_latest_checks
from lotoia.statistics.lot_report import PRIZE_HITS

CHECKED = "Conferido"
WAITING = "A conferir"
OUTSIDE = "Fora da conferência"


@st.cache_data(ttl=60, show_spinner=False)
def _cached_checks(_db_path: Any) -> dict[int, LotCheck]:
    return load_latest_checks(_db_path)


# Sem isto o número sai com separador de milhar.
PLAIN_CONTEST = {"Concurso": st.column_config.NumberColumn(format="%d")}


def lot_situation(
    lot_id: int, checks: Collection[int], checkable: Collection[int]
) -> str:
    if lot_id in checks:
        return CHECKED
    return WAITING if lot_id in checkable else OUTSIDE


def early_check_warning(
    db_path: Any, lot_ids: Collection[int], latest_contest: int
) -> str | None:
    """Avisa quando o concurso do lote ainda não saiu."""
    targets = [
        lot.target_contest
        for lot in cached_lots(db_path)
        if lot.lot_id in lot_ids and lot.target_contest
    ]
    if not targets or max(targets) <= latest_contest:
        return None
    return (
        f"Este lote foi feito para o concurso {max(targets)}, que ainda não saiu. "
        f"Se conferir agora, ele será comparado com o {latest_contest} e sairá da lista."
    )


def history_rows(
    lots: list[LotCards], checks: dict[int, LotCheck], checkable: Collection[int]
) -> list[dict[str, Any]]:
    """Uma linha por lote, do mais novo ao mais antigo."""
    rows = []
    for lot in lots:
        check = checks.get(lot.lot_id)
        hits = check.hits if check else ()
        prized = sum(value >= PRIZE_HITS for value in hits)
        rows.append(
            {
                "Lote": lot.lot_id,
                "Data": f"{lot.created_at:%d/%m/%Y}",
                "Tamanho": f"{lot.card_size} dezenas",
                "Cartões": len(lot.cards),
                "Gerador": GENERATOR_NAMES[lot.spread],
                "Situação": lot_situation(lot.lot_id, checks, checkable),
                "Concurso": check.contest if check else lot.target_contest,
                "Com 11 ou mais": f"{prized} ({percent(prized, len(hits))})"
                if hits
                else "—",
                "Melhor acerto": max(hits) if hits else None,
                "Média de acertos": round(sum(hits) / len(hits), 2) if hits else None,
            }
        )
    return rows


def card_rows(lot: LotCards, check: LotCheck | None) -> list[dict[str, Any]]:
    """Os cartões do lote e, quando conferidos, os acertos de cada um."""
    hits = check.hits if check and len(check.hits) == len(lot.cards) else None
    rows = []
    for index, card in enumerate(lot.cards):
        row: dict[str, Any] = {
            "Cartão": index + 1,
            "Dezenas": " ".join(f"{number:02d}" for number in card),
        }
        if hits:
            row["Acertos"] = hits[index]
            row["Premiado"] = "Sim" if hits[index] >= PRIZE_HITS else "Não"
        rows.append(row)
    return rows


def _render_lot_cards(
    lots: list[LotCards], checks: dict[int, LotCheck], key: str
) -> None:
    by_id = {lot.lot_id: lot for lot in lots}
    lot = by_id[
        st.selectbox(
            "Ver os cartões de um lote",
            list(by_id),
            format_func=lambda lot_id: lot_label(by_id[lot_id]),
            key=f"{key}_lot",
        )
    ]
    cards = pd.DataFrame(card_rows(lot, checks.get(lot.lot_id)))
    st.dataframe(cards, hide_index=True, use_container_width=True)
    st.download_button(
        "Baixar os cartões (CSV)",
        cards.to_csv(index=False, sep=";").encode("utf-8-sig"),
        file_name=f"lote_{lot.lot_id}.csv",
        mime="text/csv",
        key=f"{key}_download",
    )


def render_waiting_page(db_path: Any, checkable: Collection[int]) -> None:
    """Lotes gravados que ainda não foram conferidos."""
    checks = _cached_checks(db_path)
    lots = [lot for lot in cached_lots(db_path) if lot.lot_id not in checks]
    if not lots:
        st.success("Todos os lotes gravados já foram conferidos.")
        return
    columns = st.columns(2)
    columns[0].metric("Lotes a conferir", len(lots))
    columns[1].metric("Cartões a conferir", sum(len(lot.cards) for lot in lots))
    rows = history_rows(lots, checks, checkable)
    st.dataframe(
        pd.DataFrame(rows)[
            ["Lote", "Data", "Tamanho", "Cartões", "Gerador", "Situação", "Concurso"]
        ],
        hide_index=True,
        use_container_width=True,
        column_config=PLAIN_CONTEST,
    )
    _render_lot_cards(lots, checks, "waiting")


def render_history_page(db_path: Any, checkable: Collection[int]) -> None:
    """Todos os lotes gravados, com o resultado da última conferência."""
    checks = _cached_checks(db_path)
    lots = cached_lots(db_path)
    if not lots:
        st.info("Nenhum lote gravado. Gere um lote em Gerar Jogos.")
        return
    columns = st.columns(4)
    columns[0].metric("Lotes", len(lots))
    columns[1].metric("Cartões", sum(len(lot.cards) for lot in lots))
    columns[2].metric("Lotes conferidos", sum(lot.lot_id in checks for lot in lots))
    columns[3].metric(
        "Melhor acerto",
        max((max(c.hits, default=0) for c in checks.values()), default=0) or "—",
    )

    filters = st.columns(3)
    sizes = filters[0].multiselect(
        "Tamanho do cartão",
        sorted({lot.card_size for lot in lots}),
        placeholder="Todos",
    )
    generators = filters[1].multiselect(
        "Gerador", list(GENERATOR_NAMES.values()), placeholder="Todos"
    )
    situations = filters[2].multiselect(
        "Situação", [CHECKED, WAITING, OUTSIDE], placeholder="Todas"
    )
    chosen = [
        lot
        for lot in lots
        if (not sizes or lot.card_size in sizes)
        and (not generators or GENERATOR_NAMES[lot.spread] in generators)
        and (
            not situations or lot_situation(lot.lot_id, checks, checkable) in situations
        )
    ]
    if not chosen:
        st.info("Nenhum lote com esses filtros.")
        return
    st.dataframe(
        pd.DataFrame(history_rows(chosen, checks, checkable)),
        hide_index=True,
        use_container_width=True,
        height=420,
        column_config=PLAIN_CONTEST,
    )
    _render_lot_cards(chosen, checks, "history")
