from datetime import datetime

import pytest
from streamlit.testing.v1 import AppTest

from dashboard import institutional_contest_queries as queries
from dashboard.institutional_lotteries import day_label, lottery_strip_html, time_left
from lotoia.clients.draw_schedule import SAO_PAULO, next_open_draw


def _at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=SAO_PAULO)


def _page() -> None:
    from dashboard.institutional_contest_queries import render_contest_queries_page

    render_contest_queries_page()


@pytest.mark.parametrize("view", queries.VIEWS)
def test_each_view_renders(view: str) -> None:
    app = AppTest.from_function(_page, default_timeout=60)
    app.session_state["queries_view"] = view
    app.run()
    assert not app.exception
    assert not app.warning


def test_card_view_reads_a_card_and_explains_mistakes() -> None:
    app = AppTest.from_function(_page, default_timeout=60)
    app.session_state["queries_view"] = queries.VIEW_CARD
    app.run()
    app.text_input[0].set_value(" ".join(str(n) for n in range(1, 16))).run()
    assert not app.exception
    assert len(app.metric) == 6
    app.text_input[0].set_value("1 2 3").run()
    assert "Informe de 15 a 23 dezenas" in app.error[0].value


def test_ticket_counts_rows_and_columns() -> None:
    html = queries.ticket_html(range(1, 16))
    assert html.count('class="on"') == 15
    assert html.count("<small>5</small>") == 3
    assert html.count("<small>3</small>") == 5


@pytest.mark.parametrize(
    ("now", "draw"),
    [
        (_at(23, 10), _at(23, 21)),
        # Depois das 20h as apostas do dia já fecharam; na véspera de Natal é às 17h.
        (_at(23, 20, 30), _at(24, 17)),
        # 25 é feriado, 26 é sábado: o próximo é domingo de manhã.
        (_at(24, 16, 30), _at(27, 11)),
    ],
)
def test_next_open_draw(now: datetime, draw: datetime) -> None:
    assert next_open_draw(now) == draw


def test_lottery_strip_has_only_lotofacil_active() -> None:
    html = lottery_strip_html(3862, _at(23, 10))
    assert html.count("lotoia-lottery-on") == 1
    assert "Concurso 3862" in html
    assert "Faltam 11 h 00 min" in html
    assert "Sorteio hoje, 21h" in html
    assert html.count("Em breve") == 8


def test_labels() -> None:
    assert day_label(_at(27, 11), _at(24, 16, 30)) == "domingo, 11h"
    assert time_left(_at(27, 11), _at(24, 16, 30)) == "2 d 18 h"
