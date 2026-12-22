"""Runtime operacional ADM — geração CORE_002 (M-VIS-047)."""

from __future__ import annotations

from typing import Any, Callable

import pandas as pd
import streamlit as st

from lotoia.governance.lei15_core_002_sovereign import (
    resolve_core_002_batch_label,
)

MISSION_ID = "M-VIS-047"

GENERATOR_PAGE_TITLE = "Gerar jogos"

MIN_REQUESTED_GAMES = 1
MAX_REQUESTED_GAMES = 100

MULTIDEZENA_FORMAT_OPTIONS: tuple[int, ...] = tuple(range(15, 24))
PERSISTENCE_SUPPORTED_FORMATS: frozenset[int] = frozenset(range(15, 24))

MULTIDEZENA_PERSISTENCE_INFO = "Cartões de {format} dezenas, gravados no histórico."

PROHIBITED_MAIN_PHRASES: tuple[str, ...] = (
    "Geração soberana controlada. Não constitui promessa de acerto.",
    "Lote rastreável via PostgreSQL",
    "Leitura operacional Lei 15A",
    "Lei 15 + 1 reserva auditada",
    "Lei 15 + 2 reservas auditadas",
    "reserva auditada",
    "15+1",
    "15+2",
    "15+3",
    "16 a 23 dezenas significam",
    "expansão auditada",
    "Lei 15A operacional",
)

REQUIRED_MAIN_PHRASES: tuple[str, ...] = (
    GENERATOR_PAGE_TITLE,
    "Gerar lote",
    "Quantidade de jogos",
    "Quantidade de dezenas",
)


def multidezena_format_label(card_format: int) -> str:
    return f"{int(card_format)} dezenas"


def is_multidezena_persistence_supported(card_format: int) -> bool:
    return int(card_format) in PERSISTENCE_SUPPORTED_FORMATS


def multidezena_batch_label(card_format: int) -> str:
    return resolve_core_002_batch_label(int(card_format))


def validate_requested_games_count(
    raw_value: int | float | str | None,
) -> tuple[int | None, str | None]:
    try:
        value = int(raw_value)
    except (TypeError, ValueError):
        return (
            None,
            f"Informe um número inteiro entre {MIN_REQUESTED_GAMES} e {MAX_REQUESTED_GAMES}.",
        )
    if value < MIN_REQUESTED_GAMES:
        return None, f"Quantidade mínima: {MIN_REQUESTED_GAMES}."
    if value > MAX_REQUESTED_GAMES:
        return None, f"Quantidade máxima: {MAX_REQUESTED_GAMES}."
    return value, None


def games_column_labels(card_format: int) -> dict[str, str]:
    return {
        "jogo": "Cartão",
        "cartão_final": f"Dezenas ({int(card_format)} por cartão)",
    }


def render_compact_status_chips(*, generation_active: bool) -> None:
    chips = [
        "Geração ligada" if generation_active else "Geração bloqueada",
        "Padrões oficiais",
    ]
    st.markdown(
        " · ".join(f"`{chip}`" for chip in chips),
        help="Os detalhes estão nos quadros abaixo.",
    )


def render_generation_operation_block(
    *,
    latest_contest_number: int | None = None,
) -> tuple[int, int, int | None]:
    """Bloco principal limpo — quantidade, dezenas, concurso alvo, estratégia, botão.

    Returns (requested_count, selected_format, user_target_contest).
    user_target_contest é None quando o usuário escolheu "Automático (próximo)".
    """
    col_qty, col_fmt, col_target = st.columns([1.1, 1.1, 1.2])
    with col_qty:
        raw_count = st.number_input(
            "Quantidade de jogos",
            min_value=MIN_REQUESTED_GAMES,
            max_value=MAX_REQUESTED_GAMES,
            value=int(st.session_state.get("clean_law15_requested_count", 20) or 20),
            step=1,
            key="clean_law15_requested_count_input",
        )
        requested_count, count_error = validate_requested_games_count(raw_count)
        if count_error:
            st.caption(count_error)
            requested_count = int(MIN_REQUESTED_GAMES)
    with col_fmt:
        selected_format = int(
            st.selectbox(
                "Quantidade de dezenas",
                options=list(MULTIDEZENA_FORMAT_OPTIONS),
                format_func=multidezena_format_label,
                index=0,
                key="clean_law15_card_format_select",
            )
        )
        if is_multidezena_persistence_supported(selected_format):
            st.caption(MULTIDEZENA_PERSISTENCE_INFO.format(format=selected_format))
    with col_target:
        default_target = (
            int(latest_contest_number) + 1
            if latest_contest_number and latest_contest_number > 0
            else 1
        )
        target_min = max(1, int(latest_contest_number or 0) - 300)
        target_max = max(default_target, int(latest_contest_number or 0) + 10)
        target_options = ["Automático (próximo)"] + [
            f"Concurso {i}" for i in range(target_min, target_max + 1)
        ]
        target_choice = st.selectbox(
            "Concurso alvo",
            options=target_options,
            key="clean_law15_target_contest_select",
            help=(
                "Automático: gera para o próximo concurso. "
                "Ou escolha um concurso específico (passado ou futuro) para gerar e conferir imediatamente."
            ),
        )
        if target_choice == "Automático (próximo)":
            user_target_contest = None
        else:
            user_target_contest = int(target_choice.replace("Concurso ", ""))

    st.session_state["clean_law15_requested_count"] = int(
        requested_count or MIN_REQUESTED_GAMES
    )
    st.session_state["clean_law15_card_format"] = selected_format
    st.session_state["clean_law15_user_target_contest"] = user_target_contest
    generate_clicked = st.button(
        "Gerar lote", type="primary", key="clean_law15_generate_button"
    )
    st.session_state["_clean_law15_generate_clicked"] = generate_clicked
    return (
        int(requested_count or MIN_REQUESTED_GAMES),
        selected_format,
        user_target_contest,
    )


def render_generation_result_summary(result: dict[str, Any]) -> None:
    games = list(result.get("games") or [])
    display_games = list(result.get("display_games") or games)
    persisted_id = result.get("generation_event_id")
    requested = int(result.get("requested_count", 0) or 0)
    # M-VIS-047-FIX: Se temos um ID de persistência, a contagem de persistidos deve ser o total de jogos gerados
    persisted_count = int(
        result.get("games_count") 
        or (len(games) if persisted_id else 0) 
        or 0
    )
    card_format = int(result.get("selected_card_format", 15) or 15)
    persistence_status = str(result.get("persistence_status_label") or "-")
    if result.get("persistence_blocked"):
        persistence_status = "Não gravado"
    elif persisted_id:
        persistence_status = "Gravado"

    st.markdown("#### Resultado")
    cols = st.columns(4)
    cols[0].metric("Lote", str(persisted_id or "-"))
    cols[1].metric("Cartões pedidos", requested)
    cols[3].metric("Cartões gravados", persisted_count)
    cols[2].metric("Cartões gerados", len(display_games))
    st.caption(
        f"Cartões de {card_format} dezenas. Situação: {persistence_status.lower()}."
    )
    if result.get("persistence_block_reason"):
        st.warning(str(result.get("persistence_block_reason")))


def render_generation_games_table(
    games: list[dict[str, Any]],
    *,
    card_format: int,
    format_numbers: Callable[[list[int]], str],
    extract_numbers: Callable[[Any], list[int]],
) -> None:
    if not games:
        return
    rows: list[dict[str, str]] = []
    for index, game in enumerate(games):
        final_card_numbers = extract_numbers(
            game.get("final_card_numbers", game.get("numbers", []))
        )
        rows.append(
            {
                "jogo": str(index + 1),
                "cartão_final": format_numbers(final_card_numbers),
            }
        )
    st.dataframe(
        pd.DataFrame(rows).rename(columns=games_column_labels(card_format)),
        hide_index=True,
        use_container_width=True,
    )


def render_governance_expander(
    *, render_constitutional_panel: Callable[..., None]
) -> None:
    with st.expander("Como o sistema funciona hoje", expanded=False):
        render_constitutional_panel(compact=False)


def render_technical_expander(
    result: dict[str, Any], *, diagnostics: dict[str, Any]
) -> None:
    with st.expander("Detalhes técnicos", expanded=False):
        spread_generation = dict(result.get("spread_generation") or {})
        if spread_generation:
            st.write("Jogos espalhados dentro dos padrões oficiais (ADR 052).")
            st.json(spread_generation)
        st.caption(
            "Gerar jogos não é promessa de acerto. O lote fica gravado no banco."
        )
        st.json(
            {
                "generation_mode": result.get("generation_mode"),
                "policy_mode": result.get("policy_mode"),
                "generation_event_id": result.get("generation_event_id"),
                "fill_diagnostics": diagnostics,
                "multidezena_format": result.get("selected_card_format"),
                "persistence_supported": is_multidezena_persistence_supported(
                    int(result.get("selected_card_format", 15) or 15)
                ),
            }
        )
