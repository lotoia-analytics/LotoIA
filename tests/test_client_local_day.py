"""O limite diário vira à meia-noite de Brasília, não às 21h."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from lotoia.clients import local_day
from lotoia.clients.client_guard import _format_expiration, validate_request
from lotoia.clients.constants import DAILY_LIMIT
from lotoia.clients.messenger_consultor.game_handler import MessengerGameHandler
from lotoia.clients.repository import ClientRepository
from lotoia.database.database import LotoiaClientGeneration, create_database, get_session

PHONE = "5511999999999"


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    path = tmp_path / "lotoia.db"
    create_database(path)
    return path


def _clock(monkeypatch: pytest.MonkeyPatch, *moment: int) -> None:
    monkeypatch.setattr(local_day, "_now", lambda: datetime(*moment, tzinfo=UTC))


def test_limit_renews_at_midnight_in_brasilia(db_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repository = ClientRepository(db_path)
    client = repository.activate_client(phone=PHONE, plan="completo", valor_pago=9.90, name="Ana")
    _clock(monkeypatch, 2027, 1, 5, 23, 0)  # 20h em Brasília
    usage = repository.increment_daily_usage(int(client["id"]), quantidade=DAILY_LIMIT)
    assert usage["usage_date"] == date(2027, 1, 5)

    for moment in ((2027, 1, 6, 0, 30), (2027, 1, 6, 2, 59)):  # 21h30 e 23h59
        _clock(monkeypatch, *moment)
        assert validate_request(PHONE, 15, 5, db_path=db_path).error_code == "DAILY_LIMIT_REACHED"
        assert repository.get_client_status(PHONE)["saldo_hoje"] == 0

    _clock(monkeypatch, 2027, 1, 6, 3, 0)  # meia-noite
    assert validate_request(PHONE, 15, 5, db_path=db_path).ok is True
    assert repository.get_client_status(PHONE)["saldo_hoje"] == DAILY_LIMIT


def test_messenger_counts_the_same_day(db_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repository = ClientRepository(db_path)
    client_id = int(repository.activate_client(phone=PHONE, plan="completo", valor_pago=9.90)["id"])
    row = repository.log_client_generation(client_id=client_id, phone=PHONE, formato=15, quantidade=7, jogos=[])
    with get_session(db_path) as session:
        session.get(LotoiaClientGeneration, row["id"]).created_at = datetime(2027, 1, 5, 23, 0, tzinfo=UTC)
        session.commit()
    handler = MessengerGameHandler(db_path)
    _clock(monkeypatch, 2027, 1, 6, 2, 59)
    assert handler.get_global_daily_usage(client_id) == 7
    _clock(monkeypatch, 2027, 1, 6, 3, 0)
    assert handler.get_global_daily_usage(client_id) == 0


def test_expiration_shows_the_day_in_brasilia() -> None:
    assert _format_expiration(datetime(2027, 1, 31, 1, 0, tzinfo=UTC)) == "30/01/2027"
    assert _format_expiration(datetime(2027, 1, 31, 1, 0)) == "30/01/2027"
