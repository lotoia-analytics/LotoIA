from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from dashboard import institutional_app
from lotoia.database.contest_repository import ContestRepository
from lotoia.operations.lot_cards import load_lot_cards
from scripts.ops import devolver_lote_156


def _panel(lot_ids: list[int]) -> None:
    from dashboard import institutional_app as app

    app._render_structural_coverage_queue_cleanup_panel([{"generation_event_id": lot_id} for lot_id in lot_ids])


@pytest.fixture
def lot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, int]:
    db_path = tmp_path / "lotoia.db"
    monkeypatch.setattr(institutional_app, "DB_PATH", db_path)
    ContestRepository(db_path).create_table()
    return db_path, devolver_lote_156.restore(institutional_app)


def _click(page: AppTest, label: str) -> AppTest:
    return next(button for button in page.button if button.label == label).click().run()


def test_queue_is_deleted_only_after_confirmation(lot: tuple[Path, int]) -> None:
    db_path, lot_id = lot
    page = AppTest.from_function(_panel, args=([lot_id],), default_timeout=30).run()

    page = _click(page, "Limpar fila")
    assert not page.exception
    assert "não dá para desfazer" in page.warning[0].value
    assert any(f"Lote {lot_id}" in item.value and "17 cartões" in item.value for item in page.markdown)
    assert len(load_lot_cards(db_path)) == 1

    page = _click(page, "Cancelar")
    assert not page.warning
    assert len(load_lot_cards(db_path)) == 1

    page = _click(_click(page, "Limpar fila"), "Sim, apagar os lotes")
    assert not page.exception
    assert load_lot_cards(db_path) == []


def test_asks_again_when_the_queue_changed(lot: tuple[Path, int]) -> None:
    db_path, lot_id = lot
    page = AppTest.from_function(_panel, args=([lot_id],), default_timeout=30)
    page.session_state[institutional_app.QUEUE_CLEANUP_CONFIRM] = [lot_id + 1]
    page = page.run()

    assert [button.label for button in page.button] == ["Limpar fila"]
    assert len(load_lot_cards(db_path)) == 1
