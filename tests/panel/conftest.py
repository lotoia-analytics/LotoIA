"""Banco de teste com sorteios inventados, para o painel novo (ADR 054)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

import lotoia.generation.spread_payload as spread_payload
from lotoia.data.loader import load_draws_from_database
from lotoia.database.database import LotofacilOfficialHistory, create_database, get_session

FIRST, LATEST = 1, 150


@pytest.fixture
def db_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "painel.db"
    create_database(path)
    rng = np.random.default_rng(3)
    with get_session(path) as session:
        for contest in range(FIRST, LATEST + 1):
            numbers = sorted(int(n) + 1 for n in rng.permutation(25)[:15])
            session.add(
                LotofacilOfficialHistory(
                    contest_number=contest,
                    draw_date="01/01/2026",
                    numbers=",".join(map(str, numbers)),
                    is_valid=1,
                )
            )
        session.commit()
    monkeypatch.setattr(spread_payload, "load_draws", lambda: load_draws_from_database(path))
    return path
