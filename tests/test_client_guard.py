from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import inspect

from lotoia.clients.client_guard import validate_request
from lotoia.clients.constants import DAILY_LIMIT, LEGACY_PLANS
from lotoia.clients.repository import ClientRepository
from lotoia.database.database import LotoiaClient, create_database, get_engine, get_session


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    path = tmp_path / "lotoia.db"
    create_database(path)
    return path


@pytest.fixture
def larger_formats_released(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("lotoia.clients.plan_entitlements.MAX_CLIENT_FORMATO", 20)


@pytest.mark.parametrize("plan", ["completo", *LEGACY_PLANS])
def test_only_15_for_every_plan(db_path: Path, plan: str) -> None:
    if plan == "completo":
        ClientRepository(db_path).activate_client(phone="5511999999999", plan=plan, valor_pago=1.0, name="Ana")
        with get_session(db_path) as session:
            session.query(LotoiaClient).one().data_inicio = datetime.now(UTC) - timedelta(days=8)
            session.commit()
    else:
        _activate_legacy(db_path, plan=plan)

    assert validate_request("5511999999999", 15, 5, db_path=db_path).ok is True
    for formato in range(16, 21):
        blocked = validate_request("5511999999999", formato, 5, db_path=db_path)
        assert blocked.error_code == "FORMAT_NOT_ALLOWED"
        assert blocked.message == (
            "No momento, o LotoIA gera só cartões de 15 dezenas.\nMande só a quantidade, por exemplo: *5*"
        )
    status = ClientRepository(db_path).get_client_status("5511999999999")
    assert status["formato_maximo_efetivo"] == 15
    assert status["formatos_disponiveis"] == "15D"


def _activate_legacy(db_path: Path, *, plan: str = "elite") -> dict:
    repository = ClientRepository(db_path)
    config = LEGACY_PLANS[plan]
    client = repository.activate_client(
        phone="5511999999999",
        plan=plan,
        valor_pago=float(config["price"]),
        name="Ana",
        duration_days=30,
    )
    with get_session(db_path) as session:
        row = session.get(LotoiaClient, int(client["id"]))
        assert row is not None
        row.plan = plan
        row.formato_maximo = int(config["formato_max"])
        session.commit()
    return repository.get_by_phone("5511999999999") or client


def test_database_creates_whatsapp_client_tables(db_path: Path) -> None:
    tables = set(inspect(get_engine(db_path)).get_table_names())
    assert "lotoia_clients" in tables
    assert "lotoia_client_daily_usage" in tables
    assert "lotoia_client_generations" in tables


def test_validate_request_client_not_found(db_path: Path) -> None:
    result = validate_request("5511888888888", 15, 5, db_path=db_path)
    assert result.ok is False
    assert result.error_code == "CLIENT_NOT_FOUND"


def test_validate_request_plan_expired(db_path: Path) -> None:
    client = _activate_legacy(db_path, plan="basico")
    with get_session(db_path) as session:
        row = session.get(LotoiaClient, int(client["id"]))
        assert row is not None
        row.data_expiracao = datetime.now(UTC) - timedelta(days=1)
        row.status = "expirado"
        session.commit()
    result = validate_request("5511999999999", 15, 5, db_path=db_path)
    assert result.ok is False
    assert result.error_code == "PLAN_EXPIRED"


def test_validate_request_legacy_basico_blocks_17d(db_path: Path) -> None:
    _activate_legacy(db_path, plan="basico")
    result = validate_request("5511999999999", 17, 5, db_path=db_path)
    assert result.ok is False
    assert result.error_code == "FORMAT_NOT_ALLOWED"
    assert "15 dezenas" in str(result.message)


def test_validate_request_legacy_plus_allows_15_and_16_only(db_path: Path, larger_formats_released: None) -> None:
    _activate_legacy(db_path, plan="plus")
    assert validate_request("5511999999999", 15, 5, db_path=db_path).ok is True
    assert validate_request("5511999999999", 16, 5, db_path=db_path).ok is True
    blocked = validate_request("5511999999999", 17, 5, db_path=db_path)
    assert blocked.ok is False
    assert blocked.error_code == "FORMAT_NOT_ALLOWED"


def test_validate_request_invalid_quantity(db_path: Path) -> None:
    _activate_legacy(db_path, plan="elite")
    result = validate_request("5511999999999", 15, 15, db_path=db_path)
    assert result.ok is False
    assert result.error_code == "INVALID_QUANTITY"


def test_validate_request_daily_limit_partial(db_path: Path) -> None:
    client = _activate_legacy(db_path, plan="elite")
    repository = ClientRepository(db_path)
    repository.increment_daily_usage(int(client["id"]), quantidade=25)
    result = validate_request("5511999999999", 15, 10, db_path=db_path)
    assert result.ok is False
    assert result.error_code == "DAILY_LIMIT_PARTIAL"
    assert result.restante == 5


def test_validate_request_ok(db_path: Path, larger_formats_released: None) -> None:
    _activate_legacy(db_path, plan="pro")
    result = validate_request("5511999999999", 18, 10, db_path=db_path)
    assert result.ok is True
    assert result.formato == 18
    assert result.quantidade == 10


def test_list_clients_with_stats_aggregates_generations(db_path: Path) -> None:
    client = _activate_legacy(db_path, plan="pro")
    repository = ClientRepository(db_path)
    repository.log_client_generation(
        client_id=int(client["id"]),
        phone=str(client["phone"]),
        formato=15,
        quantidade=2,
        jogos=[{"numbers": list(range(1, 16))}, {"numbers": list(range(1, 16))}],
        concurso_alvo=3709,
    )

    rows = repository.list_clients_with_stats()
    assert len(rows) == 1
    assert rows[0]["nome"] == "Ana"
    assert rows[0]["total_geracoes"] == 1
    assert rows[0]["total_jogos"] == 2
    assert rows[0]["status"] == "ativo"
