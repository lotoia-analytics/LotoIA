"""Fileira de loterias da Caixa no Painel Inicial: só a Lotofácil funciona hoje."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import streamlit as st

from lotoia.clients.draw_schedule import (
    SAO_PAULO,
    bets_close,
    next_open_draw,
    resolve_open_contest,
)

COMING_SOON = (
    ("Mega-Sena", "#209869"),
    ("Quina", "#260085"),
    ("Lotomania", "#F78100"),
    ("Dupla Sena", "#A61324"),
    ("Timemania", "#00A54F"),
    ("Dia de Sorte", "#CB852B"),
    ("Super Sete", "#A8CF45"),
    ("+Milionária", "#2E3078"),
)
WEEKDAYS = ("segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo")


def _hour(moment: datetime) -> str:
    return f"{moment.hour}h{moment.minute:02d}" if moment.minute else f"{moment.hour}h"


def day_label(moment: datetime, now: datetime) -> str:
    """ "hoje, 21h", "amanhã, 11h" ou "domingo, 11h"."""
    moment, now = moment.astimezone(SAO_PAULO), now.astimezone(SAO_PAULO)
    days = (moment.date() - now.date()).days
    names = {0: "hoje", 1: "amanhã"}
    return f"{names.get(days, WEEKDAYS[moment.weekday()])}, {_hour(moment)}"


def time_left(moment: datetime, now: datetime) -> str:
    minutes = max(0, int((moment - now).total_seconds() // 60))
    days, minutes = divmod(minutes, 24 * 60)
    hours, minutes = divmod(minutes, 60)
    if days:
        return f"{days} d {hours} h"
    return f"{hours} h {minutes:02d} min" if hours else f"{minutes} min"


def lottery_strip_html(contest: int | None, now: datetime) -> str:
    draw = next_open_draw(now)
    title = f"Concurso {contest}" if contest else "Próximo concurso"
    active = (
        '<div class="lotoia-lottery lotoia-lottery-on"><strong>Lotofácil</strong>'
        f"<span>{title}</span>"
        f"<em>Faltam {time_left(draw, now)}</em>"
        f"<span>Sorteio {day_label(draw, now)}</span>"
        f"<span>Apostas até {day_label(bets_close(draw), now)}</span></div>"
    )
    soon = "".join(
        f'<div class="lotoia-lottery"><i style="background:{color}"></i>'
        f"<strong>{name}</strong><span>Em breve</span></div>"
        for name, color in COMING_SOON
    )
    return f'<div class="lotoia-lotteries">{active}{soon}</div>'


@st.cache_data(ttl=60, show_spinner=False)
def _open_contest(_db_path: Any) -> int | None:
    return resolve_open_contest(_db_path)


@st.fragment(run_every=60)
def render_lottery_strip(db_path: Any) -> None:
    st.markdown(
        lottery_strip_html(_open_contest(db_path), datetime.now(UTC)),
        unsafe_allow_html=True,
    )
