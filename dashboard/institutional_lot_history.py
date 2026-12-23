"""Histórico: todos os lotes gravados e a situação de cada um — ADR 053."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import Any

import pandas as pd
import streamlit as st

from dashboard.institutional_lot_coverage import (
    GENERATOR_NAMES,
    best_prize,
    cached_lots,
    lot_label,
)
from lotoia.operations.contest_prizes import load_contest_prizes
from lotoia.operations.lot_cards import LotCards, LotCheck, load_latest_checks
from lotoia.statistics.lot_report import PRIZE_HITS
from lotoia.statistics.prize_value import card_prize, format_brl, total_prize

PRIZED = "Premiado"
NO_PRIZE = "Sem prêmio"
WAITING = "A conferir"
OUTSIDE = "Fora da conferência"


@st.cache_data(ttl=60, show_spinner=False)
def cached_checks(_db_path: Any) -> dict[int, LotCheck]:
    return load_latest_checks(_db_path)


@st.cache_data(ttl=60, show_spinner=False)
def cached_prizes(
    _db_path: Any, contests: tuple[int, ...]
) -> dict[int, dict[int, float]]:
    return load_contest_prizes(_db_path, contests=contests)


# Sem isto o número sai com separador de milhar.
PLAIN_CONTEST = {"Concurso": st.column_config.NumberColumn(format="%d")}


def prized_count(check: LotCheck) -> int:
    return sum(value >= PRIZE_HITS for value in check.hits)


def lot_prize(
    lot: LotCards, check: LotCheck, prizes: Mapping[int, float]
) -> float | None:
    """Soma dos prêmios do lote no concurso em que ele foi conferido."""
    return total_prize(
        card_prize(lot.card_size, hits, prizes) for hits in check.hits
    )


def lot_situation(
    lot_id: int, checks: dict[int, LotCheck], checkable: Collection[int]
) -> str:
    if lot_id in checks:
        return PRIZED if prized_count(checks[lot_id]) else NO_PRIZE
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
    lots: list[LotCards],
    checks: dict[int, LotCheck],
    checkable: Collection[int],
    prizes: Mapping[int, Mapping[int, float]],
) -> list[dict[str, Any]]:
    """Uma linha por lote, do mais novo ao mais antigo."""
    rows = []
    for lot in lots:
        check = checks.get(lot.lot_id)
        rows.append(
            {
                "Lote": lot.lot_id,
                "Data": f"{lot.created_at:%d/%m/%Y}",
                "Tamanho": f"{lot.card_size} dezenas",
                "Cartões": len(lot.cards),
                "Gerador": GENERATOR_NAMES[lot.spread],
                "Situação": lot_situation(lot.lot_id, checks, checkable),
                "Concurso": check.contest if check else lot.target_contest,
                "Premiados": f"{prized_count(check)} de {len(check.hits)}"
                if check
                else "—",
                "Melhor prêmio": best_prize(max(check.hits, default=0))
                if check
                else "—",
                "Valor do prêmio": format_brl(
                    lot_prize(lot, check, prizes.get(check.contest, {}))
                )
                if check and prized_count(check)
                else "—",
            }
        )
    return rows


def card_rows(
    lot: LotCards, check: LotCheck | None, prizes: Mapping[int, float]
) -> list[dict[str, Any]]:
    """Todos os cartões antes da conferência; depois dela, só os premiados."""
    hits = check.hits if check and len(check.hits) == len(lot.cards) else None
    rows = []
    for index, card in enumerate(lot.cards):
        if hits and hits[index] < PRIZE_HITS:
            continue
        row: dict[str, Any] = {
            "Cartão": index + 1,
            "Dezenas": " ".join(f"{number:02d}" for number in card),
        }
        if hits:
            row["Acertos"] = hits[index]
            row["Valor do prêmio"] = format_brl(
                card_prize(len(card), hits[index], prizes)
            )
        rows.append(row)
    return rows


def _render_lot_cards(
    lots: list[LotCards],
    checks: dict[int, LotCheck],
    prizes: Mapping[int, Mapping[int, float]],
    key: str,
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
    check = checks.get(lot.lot_id)
    contest_prizes = prizes.get(check.contest, {}) if check else {}
    if check:
        value = (
            f" Valor do prêmio: {format_brl(lot_prize(lot, check, contest_prizes))}."
            if prized_count(check)
            else ""
        )
        st.caption(
            f"{prized_count(check)} premiado(s) de {len(lot.cards)} cartões, no "
            f"concurso {check.contest}.{value}"
        )
    rows = card_rows(lot, check, contest_prizes)
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
    else:
        st.info("Nenhum cartão premiado neste lote.")
    st.download_button(
        "Baixar todos os cartões do lote (CSV)",
        pd.DataFrame(card_rows(lot, None, {})).to_csv(index=False, sep=";").encode("utf-8-sig"),
        file_name=f"lote_{lot.lot_id}.csv",
        mime="text/csv",
        key=f"{key}_download",
    )


def render_history_page(db_path: Any, checkable: Collection[int]) -> None:
    """Todos os lotes gravados, com o resultado da última conferência."""
    checks = cached_checks(db_path)
    lots = cached_lots(db_path)
    if not lots:
        st.info("Nenhum lote gravado. Gere um lote em Gerar Jogos.")
        return
    prizes = cached_prizes(db_path, tuple(sorted({c.contest for c in checks.values()})))
    columns = st.columns(4)
    columns[0].metric("Lotes", len(lots))
    prized_lots = sum(prized_count(check) > 0 for check in checks.values())
    columns[1].metric("Lotes com prêmio", f"{prized_lots} de {len(checks)}")
    columns[2].metric(
        "Cartões premiados", sum(prized_count(check) for check in checks.values())
    )
    columns[3].metric(
        "Melhor prêmio",
        best_prize(max((max(c.hits, default=0) for c in checks.values()), default=0)),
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
        "Situação", [PRIZED, NO_PRIZE, WAITING, OUTSIDE], placeholder="Todas"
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
        pd.DataFrame(history_rows(chosen, checks, checkable, prizes)),
        hide_index=True,
        use_container_width=True,
        height=420,
        column_config=PLAIN_CONTEST,
    )
    _render_lot_cards(chosen, checks, prizes, "history")
