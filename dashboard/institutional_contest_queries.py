"""Consultas: concursos oficiais, dezenas, movimentação, padrões e um cartão."""

from __future__ import annotations

from collections.abc import Sequence

import pandas as pd
import streamlit as st

from dashboard.institutional_official_patterns import cached_pattern_memory
from lotoia.data.loader import load_draws
from lotoia.statistics.contest_queries import (
    ABOVE,
    BELOW,
    QUERY_LABELS,
    ContestHistory,
    Cycle,
    NumberStats,
    PatternCheck,
    parse_card,
)
from lotoia.statistics.official_pattern_memory import (
    LABELS,
    LONGEST_RUN,
    REPEAT,
    SUM,
    OfficialPatternMemory,
)

VIEW_CONTEST = "Concurso"
VIEW_RECENT = "Últimos concursos"
VIEW_NUMBERS = "Dezenas"
VIEW_MOVES = "Movimentação e ciclo"
VIEW_PATTERNS = "Padrões"
VIEW_CARD = "Analisar cartão"
VIEWS = (
    VIEW_CONTEST,
    VIEW_RECENT,
    VIEW_NUMBERS,
    VIEW_MOVES,
    VIEW_PATTERNS,
    VIEW_CARD,
)
WINDOWS = (10, 20, 30, 50, 100, 300)
ALL_CONTESTS = "Todos"
SORT_FREQUENT = "Mais sorteadas"
SORT_DELAYED = "Mais atrasadas"
SORT_NUMBER = "Ordem das dezenas"

SHORT_LABELS = {
    REPEAT: "Repetidas",
    SUM: "Soma",
    LONGEST_RUN: "Sequência",
    "pares": "Pares",
    "primos": "Primos",
    "baixas": "01 a 12",
    "moldura": "Moldura",
    **{f"linha_{i}": f"Linha {i}" for i in range(1, 6)},
    **{f"coluna_{i}": f"Coluna {i}" for i in range(1, 6)},
}


@st.cache_resource(ttl=600, show_spinner=False)
def _history() -> ContestHistory:
    return ContestHistory.build(load_draws())


def _percent(share: float) -> str:
    return f"{100 * share:.1f}%".replace(".", ",")


def _contests(count: int) -> str:
    return "1 concurso" if count == 1 else f"{count} concursos"


def ticket_html(numbers: Sequence[int]) -> str:
    """Volante 5 x 5, com o total de cada linha e coluna."""
    marked = set(numbers)
    columns = [sum(n in marked for n in range(c, 26, 5)) for c in range(1, 6)]
    cells = "<span></span>" + "".join(f"<small>{count}</small>" for count in columns)
    for start in range(1, 26, 5):
        row = range(start, start + 5)
        cells += f"<small>{sum(n in marked for n in row)}</small>"
        cells += "".join(
            f'<b class="{"on" if n in marked else ""}">{n:02d}</b>' for n in row
        )
    return f'<div class="lotoia-ticket">{cells}</div>'


def score_html(checks: Sequence[PatternCheck]) -> str:
    inside = sum(check.inside for check in checks)
    return (
        f'<div class="lotoia-score"><strong>{inside} de {len(checks)}</strong>'
        "<span>padrões na faixa normal</span>"
        f'<div><i style="width:{100 * inside / len(checks):.0f}%"></i></div></div>'
    )


def checks_html(checks: Sequence[PatternCheck]) -> str:
    return (
        '<div class="lotoia-checks">'
        + "".join(
            f'<div class="{"in" if check.inside else "out"}">'
            f"<span>{check.label}</span>"
            f"<strong>{check.value}<em>{'✓' if check.inside else '✗'}</em></strong>"
            f"<small>Normal: {check.low} a {check.high}</small></div>"
            for check in checks
        )
        + "</div>"
    )


def recent_rows(
    history: ContestHistory, memory: OfficialPatternMemory, window: int
) -> list[dict[str, object]]:
    rows = []
    for position in reversed(
        range(max(0, len(history.draws) - window), len(history.draws))
    ):
        draw = history.draws[position]
        checks = history.scoreboard(position, memory)
        rows.append(
            {
                "Concurso": draw.contest,
                "Data": draw.date,
                "Na faixa": f"{sum(c.inside for c in checks)} de {len(checks)}",
                **{
                    SHORT_LABELS[c.key]: f"{c.value} {'✓' if c.inside else '✗'}"
                    for c in checks
                },
                "Dezenas": " ".join(f"{n:02d}" for n in sorted(draw.numbers)),
            }
        )
    return rows


def recent_table_html(rows: Sequence[dict[str, object]]) -> str:
    columns = ["Concurso", "Data", "Na faixa", *(SHORT_LABELS[key] for key in LABELS)]

    def cell(row: dict[str, object], column: str) -> str:
        text = str(row.get(column, "—"))
        kind = {"✓": "in", "✗": "out"}.get(text[-1:], "")
        return f'<td class="{kind}">{text}</td>'

    head = "".join(f"<th>{column}</th>" for column in columns)
    body = "".join(
        "<tr>" + "".join(cell(row, column) for column in columns) + "</tr>"
        for row in rows
    )
    return (
        '<div class="lotoia-scroll"><table class="lotoia-grid">'
        f"<thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"
    )


def sort_numbers(stats: Sequence[NumberStats], order: str) -> list[NumberStats]:
    if order == SORT_FREQUENT:
        return sorted(stats, key=lambda s: (-s.count, s.number))
    if order == SORT_DELAYED:
        return sorted(stats, key=lambda s: (-s.delay, s.number))
    return sorted(stats, key=lambda s: s.number)


def numbers_html(stats: Sequence[NumberStats]) -> str:
    kinds = {ABOVE: "above", BELOW: "below"}
    return (
        '<div class="lotoia-numbers">'
        + "".join(
            f'<div class="{kinds.get(s.level, "")}"><strong>{s.number:02d}</strong>'
            f"<span>{_percent(s.share)}</span><small>atraso {s.delay}</small>"
            f'<div><i style="width:{100 * s.share:.0f}%"></i></div></div>'
            for s in stats
        )
        + "</div>"
    )


def moves_html(
    history: ContestHistory, window: int, stats: Sequence[NumberStats]
) -> str:
    """Um concurso por linha e uma dezena por coluna, do mais novo ao mais antigo."""
    closed = {c.last_contest: c.length for c in history.cycles if not c.missing}
    head = "".join(f"<th>{n:02d}</th>" for n in range(1, 26))
    body = ""
    for draw in reversed(history.draws[-window:]):
        if draw.contest in closed:
            body += (
                '<tr class="cycle"><td colspan="26">Ciclo fechado no concurso '
                f"{draw.contest}, em {_contests(closed[draw.contest])}</td></tr>"
            )
        drawn = set(draw.numbers)
        body += f"<tr><th>{draw.contest}</th>" + "".join(
            f'<td class="on">{n:02d}</td>' if n in drawn else "<td></td>"
            for n in range(1, 26)
        )
        body += "</tr>"
    foot = "".join(
        f"<tr><th>{label}</th>"
        + "".join(f"<td>{value(s)}</td>" for s in stats)
        + "</tr>"
        for label, value in (
            ("Saiu", lambda s: s.count),
            ("Atraso atual", lambda s: s.delay),
            ("Maior atraso", lambda s: s.longest_delay),
            ("Maior sequência", lambda s: s.longest_streak),
        )
    )
    return (
        '<div class="lotoia-scroll"><table class="lotoia-grid lotoia-moves">'
        f"<thead><tr><th>Concurso</th>{head}</tr></thead>"
        f"<tbody>{body}</tbody><tfoot>{foot}</tfoot></table></div>"
    )


def cycle_message(cycle: Cycle) -> tuple[str, str]:
    if not cycle.missing:
        return (
            f"Ciclo fechado no concurso {cycle.last_contest}",
            f"As 25 dezenas saíram em {_contests(cycle.length)}. "
            "O próximo concurso abre outro ciclo.",
        )
    names = ", ".join(f"{n:02d}" for n in cycle.missing)
    count = len(cycle.missing)
    left = "Falta 1 dezena" if count == 1 else f"Faltam {count} dezenas"
    return (
        f"{left} para fechar o ciclo: {names}",
        f"Ciclo aberto no concurso {cycle.first_contest}, há {_contests(cycle.length)}.",
    )


def _window(key: str, *, everything: bool = True, default: int = 0) -> int:
    options: list[int | str] = list(WINDOWS)
    if everything:
        options.append(ALL_CONTESTS)
    choice = st.radio(
        "Quantos concursos olhar", options, index=default, horizontal=True, key=key
    )
    return len(_history().draws) if choice == ALL_CONTESTS else int(choice)


def _render_contest(history: ContestHistory, memory: OfficialPatternMemory) -> None:
    first, last = history.draws[0].contest, history.draws[-1].contest
    contest = st.number_input(
        "Número do concurso",
        min_value=first,
        max_value=last,
        value=last,
        step=1,
        help="Digite qualquer concurso já sorteado.",
    )
    position = history.position(int(contest))
    if position is None:
        st.warning(f"O concurso {contest} não está no banco.")
        return
    draw = history.draws[position]
    checks = history.scoreboard(position, memory)
    ticket, score = st.columns([1, 1.6], gap="large")
    with ticket:
        st.markdown(f"##### Concurso {draw.contest}, {draw.date}")
        st.markdown(ticket_html(draw.numbers), unsafe_allow_html=True)
        st.caption("Os números na borda contam as dezenas de cada linha e coluna.")
    with score:
        st.markdown(score_html(checks) + checks_html(checks), unsafe_allow_html=True)


def _render_recent(history: ContestHistory, memory: OfficialPatternMemory) -> None:
    window = _window("queries_recent_window", everything=False, default=1)
    rows = recent_rows(history, memory, window)
    st.markdown(recent_table_html(rows), unsafe_allow_html=True)
    st.caption("✓ dentro da faixa normal, ✗ fora dela.")
    st.download_button(
        "Baixar em CSV",
        pd.DataFrame(rows).to_csv(index=False, sep=";").encode("utf-8-sig"),
        file_name=f"lotoia-ultimos-{window}-concursos.csv",
        mime="text/csv",
    )


def _render_numbers(history: ContestHistory) -> None:
    window = _window("queries_numbers_window", default=3)
    order = st.radio(
        "Ordenar por",
        (SORT_FREQUENT, SORT_DELAYED, SORT_NUMBER),
        horizontal=True,
        key="queries_numbers_order",
    )
    stats = sort_numbers(history.number_stats(window), order)
    st.markdown(numbers_html(stats), unsafe_allow_html=True)
    st.caption(
        "O esperado é cada dezena sair em 60% dos concursos. Azul saiu mais e laranja "
        "saiu menos do que a variação comum do sorteio. Atraso é há quantos concursos "
        "a dezena não sai."
    )


def _render_moves(history: ContestHistory) -> None:
    title, detail = cycle_message(history.cycles[-1])
    with st.container(border=True):
        st.markdown(f"##### {title}")
        st.write(detail)
        closed = [cycle.length for cycle in history.cycles if not cycle.missing]
        if closed:
            mean = f"{sum(closed) / len(closed):.1f}".replace(".", ",")
            st.caption(
                f"Em {len(closed)} ciclos fechados, a média é de {mean} concursos. "
                f"O mais longo levou {max(closed)}."
            )
    window = _window("queries_moves_window", everything=False)
    st.markdown(
        moves_html(history, window, history.number_stats(window)),
        unsafe_allow_html=True,
    )


def _render_patterns(history: ContestHistory) -> None:
    key = st.selectbox(
        "Padrão", list(QUERY_LABELS), format_func=QUERY_LABELS.__getitem__
    )
    window = _window("queries_patterns_window", default=4)
    st.dataframe(
        pd.DataFrame(
            {
                "Valor": row.value,
                "Vezes": row.count,
                "Nos concursos": _percent(row.share),
                "Esperado ao acaso": _percent(row.chance),
                "Último concurso": row.last_contest,
                "Atraso": row.delay,
            }
            for row in history.pattern_values(key, window)
        ),
        hide_index=True,
        use_container_width=True,
        column_config={"Último concurso": st.column_config.NumberColumn(format="%d")},
    )


def _render_card(history: ContestHistory, memory: OfficialPatternMemory) -> None:
    text = st.text_input(
        "Dezenas do cartão",
        placeholder="01 02 04 05 08 09 10 12 13 16 18 20 21 23 25",
        help="De 15 a 23 dezenas, separadas por espaço, vírgula ou traço.",
    )
    if not text.strip():
        st.caption("Cole ou digite as dezenas e aperte Enter.")
        return
    try:
        reading = history.read_card(parse_card(text), memory)
    except ValueError as exc:
        st.error(str(exc))
        return
    prized = sum(reading.past_hits.values())
    ticket, score = st.columns([1, 1.6], gap="large")
    with ticket:
        st.markdown(f"##### Cartão de {len(reading.numbers)} dezenas")
        st.markdown(ticket_html(reading.numbers), unsafe_allow_html=True)
        st.metric("Chance de fazer 11 ou mais", _percent(reading.prize_chance))
        st.caption(
            "É a mesma chance de qualquer cartão deste tamanho, "
            "dentro ou fora das faixas."
        )
    with score:
        st.markdown(
            score_html(reading.checks) + checks_html(reading.checks),
            unsafe_allow_html=True,
        )
    st.markdown(
        f"##### Se jogado em todos os {len(history.draws)} concursos, "
        f"teria premiado em {prized}"
    )
    for column, (hits, count) in zip(
        st.columns(len(reading.past_hits)), reading.past_hits.items(), strict=True
    ):
        column.metric(f"{hits} acertos", count)


def render_contest_queries_page() -> None:
    st.subheader("Consultas")
    try:
        history = _history()
        memory = cached_pattern_memory(history.draws[-1].contest)
    except (RuntimeError, ValueError) as exc:
        st.warning(f"Consultas indisponíveis: {exc}")
        return
    st.caption(
        f"{len(history.draws)} concursos oficiais, até o {history.draws[-1].contest}. "
        "As consultas mostram o que já saiu e não preveem as próximas dezenas."
    )
    view = st.radio(
        "O que consultar",
        VIEWS,
        horizontal=True,
        label_visibility="collapsed",
        key="queries_view",
    )
    if view == VIEW_CONTEST:
        _render_contest(history, memory)
    elif view == VIEW_RECENT:
        _render_recent(history, memory)
    elif view == VIEW_NUMBERS:
        _render_numbers(history)
    elif view == VIEW_MOVES:
        _render_moves(history)
    elif view == VIEW_PATTERNS:
        _render_patterns(history)
    else:
        _render_card(history, memory)
