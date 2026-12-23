from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from lotoia.clients import draw_schedule
from lotoia.clients.draw_schedule import SAO_PAULO, resolve_open_contest, scheduled_draw
from lotoia.database.contest_repository import ContestRepository
from lotoia.database.database import create_database


def _at(text: str) -> datetime:
    return datetime.strptime(text, "%d/%m/%Y %H:%M").replace(tzinfo=SAO_PAULO)


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        ("23/12/2026", "21:00"),
        ("24/12/2026", "17:00"),
        ("25/12/2026", None),
        ("26/12/2026", None),  # sábado
        ("27/12/2026", "11:00"),  # domingo
        ("31/12/2026", None),
        ("16/02/2026", None),  # Carnaval
        ("17/02/2026", None),
        ("18/02/2026", "21:00"),
        ("03/04/2026", None),  # Sexta-feira Santa
        ("04/06/2026", None),  # Corpus Christi
        ("26/03/2027", None),  # Sexta-feira Santa
    ],
)
def test_scheduled_draw(day: str, expected: str | None) -> None:
    draw = scheduled_draw(_at(f"{day} 00:00").date())
    assert (draw and f"{draw:%H:%M}") == expected


@pytest.mark.parametrize(
    ("latest_draw", "now", "expected"),
    [
        ("22/12/2026", "23/12/2026 19:59", 3862),
        ("22/12/2026", "23/12/2026 20:00", 3863),  # apostas fechadas, sorteio às 21h
        ("22/12/2026", "23/12/2026 21:00", 3863),
        ("22/12/2026", "24/12/2026 00:30", 3863),  # de madrugada, ainda sem o resultado
        ("23/12/2026", "23/12/2026 23:00", 3862),  # o resultado já entrou
        ("23/12/2026", "24/12/2026 15:59", 3862),
        ("23/12/2026", "24/12/2026 16:00", 3863),
        ("24/12/2026", "25/12/2026 22:00", 3862),  # Natal
        ("24/12/2026", "26/12/2026 21:59", 3862),  # sábado
        ("24/12/2026", "26/12/2026 22:00", 3863),  # fecham as apostas de domingo
        ("19/12/2026", "19/12/2026 23:30", 3862),  # sorteio no sábado, sem o de domingo
        ("19/12/2026", "20/12/2026 12:00", 3862),
        ("24/12/2026", "27/12/2026 11:30", 3863),  # domingo de manhã
        ("03/09/2026", "09/09/2026 15:00", 3862),  # sorteios suspensos: vale o banco
    ],
)
def test_open_contest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, latest_draw: str, now: str, expected: int
) -> None:
    db_path = tmp_path / "lotoia.db"
    create_database(db_path)
    ContestRepository(db_path).save_official_history_contest(
        {"concurso": 3861, "data": latest_draw, "dezenas": [f"{n:02d}" for n in range(1, 16)]}
    )
    monkeypatch.setattr(draw_schedule, "_now", lambda: _at(now))
    assert resolve_open_contest(db_path) == expected
