from __future__ import annotations

from pathlib import Path

import pytest

from dashboard import institutional_app
from lotoia.database.contest_repository import ContestRepository
from lotoia.operations.lot_cards import load_lot_cards
from scripts.ops import devolver_lote_156 as script


def test_restores_the_exact_lot_for_checking(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_path = tmp_path / "lotoia.db"
    monkeypatch.setattr(institutional_app, "DB_PATH", db_path)
    repository = ContestRepository(db_path)
    repository.create_table()
    repository.save_contest(
        {
            "concurso": 3861,
            "data": "22/12/2026",
            "dezenas": "02 03 04 05 08 09 10 11 12 15 16 17 18 19 20".split(),
        }
    )

    lot_id = script.restore(institutional_app)

    [lot] = load_lot_cards(db_path)
    assert (lot.lot_id, lot.target_contest, lot.spread) == (lot_id, 3861, True)
    assert [list(card) for card in lot.cards] == script.CARDS
    assert lot.created_at.replace(tzinfo=None) == script.CREATED_AT.replace(tzinfo=None)
    groups = institutional_app._load_official_conference_generation_groups(page_load=True)
    assert [group["generation_event_id"] for group in groups] == [lot_id]
