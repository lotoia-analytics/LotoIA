from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from dashboard import institutional_app
from dashboard.institutional_lot_coverage import cached_lots, cached_performance
from dashboard.institutional_lot_history import cached_checks, cached_prizes
from lotoia.database.contest_repository import ContestRepository
from lotoia.operations.lot_cards import load_latest_checks
from scripts.ops import devolver_lote_156

CONTEST_3861 = "02 03 04 05 08 09 10 11 12 15 16 17 18 19 20".split()
CONTEST_3862 = "01 02 03 04 05 06 07 08 09 10 11 12 13 14 15".split()


def _panel() -> None:
    import streamlit as st

    from dashboard import institutional_app as app

    if st.session_state.get("institutional_page_id", "home") == "home":
        app._render_home_page({})
    else:
        app._render_results_page({})


def _start(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, contests: dict[int, list[str]]) -> tuple[AppTest, int]:
    db_path = tmp_path / "lotoia.db"
    monkeypatch.setattr(institutional_app, "DB_PATH", db_path)
    institutional_app.st.cache_data.clear()
    for cached in (cached_lots, cached_checks, cached_performance, cached_prizes):
        cached.clear()
    repository = ContestRepository(db_path)
    repository.create_table()
    for number, numbers in contests.items():
        repository.save_contest({"concurso": number, "data": "22/12/2026", "dezenas": numbers, "metadata_json": {"listaRateioPremio": [{"faixa": 5, "valorPremio": 7.0}]}})
    lot_id = devolver_lote_156.restore(institutional_app)
    return AppTest.from_function(_panel, default_timeout=60).run(), lot_id


def _click(page: AppTest, label: str) -> AppTest:
    return next(button for button in page.button if button.label == label).click().run()


def test_check_button_checks_the_lot_against_its_own_contest(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    contests = {3861: CONTEST_3861, 3862: CONTEST_3862}
    page, lot_id = _start(tmp_path, monkeypatch, contests)
    assert not page.exception

    page = _click(page, "Conferir")

    assert not page.exception
    assert page.success[0].value == f"Lote {lot_id} conferido com o concurso 3861."
    metrics = {metric.label: metric.value for metric in page.metric}
    assert metrics["Concurso"] == "3861"
    assert metrics["Cartões premiados"] == "4 de 17"
    assert metrics["Valor do prêmio"] == "R$ 28,00"
    check = load_latest_checks(institutional_app.DB_PATH)[lot_id]
    assert (check.contest, sum(hits >= 11 for hits in check.hits)) == (3861, 4)

    page.session_state["institutional_page_id"] = "home"
    page = page.run()
    assert "Conferir" not in [button.label for button in page.button]


def test_lot_waiting_for_its_draw_is_not_checked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    page, _ = _start(tmp_path, monkeypatch, {3860: CONTEST_3862})

    page = _click(page, "Conferir")

    assert not page.exception
    assert load_latest_checks(institutional_app.DB_PATH) == {}
    assert "Conferir lote selecionado" in [button.label for button in page.button]
