"""Quem pagou não fica sem acesso: nova tentativa, busca no Asaas e aviso ao dono."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from backend import asaas_webhook as route
from lotoia.clients import asaas_webhook
from lotoia.clients.asaas_client import AsaasClient
from lotoia.clients.constants import OWNER_WHATSAPP
from lotoia.clients.payment_recovery import recover_payments
from lotoia.clients.repository import ClientRepository
from lotoia.clients.subscription import ACTIVATION_FAILED_MESSAGE, SubscriptionFlow
from lotoia.database.database import LotoiaClientPayment, create_database, get_session

PHONE = "5565999990001"
TODAY = date(2027, 1, 20)


class _Evolution:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []
        self.dead_phones: set[str] = set()

    def send_text(self, phone: str, message: str) -> bool:
        if phone in self.dead_phones:
            return False
        self.sent.append((phone, message))
        return True

    def to(self, phone: str) -> list[str]:
        return [message for number, message in self.sent if number == phone]


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    path = tmp_path / "lotoia.db"
    create_database(path)
    return path


@pytest.fixture
def evolution() -> _Evolution:
    return _Evolution()


@pytest.fixture(autouse=True)
def _isolated(monkeypatch: pytest.MonkeyPatch, evolution: _Evolution) -> None:
    monkeypatch.setattr(asaas_webhook, "_reported", set())
    monkeypatch.setattr(asaas_webhook, "_resolve_customer_name", lambda payment: "Maria")
    monkeypatch.setattr(asaas_webhook, "EvolutionApiClient", lambda: evolution)


@pytest.fixture
def database_down(monkeypatch: pytest.MonkeyPatch):
    def _down(self: ClientRepository, **_: object) -> None:
        raise RuntimeError("banco fora do ar")

    with monkeypatch.context() as patch:
        patch.setattr(ClientRepository, "activate_client", _down)
        yield patch


def _payment(payment_id: str = "pay_1", reference: str = f"lotoia:completo:{PHONE}", **extra: object) -> dict:
    return {"id": payment_id, "status": "RECEIVED", "value": 9.9, "externalReference": reference, **extra}


def _asaas(monkeypatch: pytest.MonkeyPatch, payments: list[dict]) -> list[dict]:
    calls: list[dict] = []

    def _request(self, method, path, body=None, params=None):
        calls.append(params)
        rows = payments[params["offset"] : params["offset"] + params["limit"]]
        return {"data": rows, "hasMore": params["offset"] + len(rows) < len(payments)}

    monkeypatch.setattr(AsaasClient, "_request", _request)
    return calls


def _days_left(db_path: Path) -> int:
    return int((ClientRepository(db_path).get_client_status(PHONE) or {}).get("dias_restantes") or 0)


def _webhook(db_path: Path, monkeypatch: pytest.MonkeyPatch, payment: dict) -> int:
    monkeypatch.delenv("ASAAS_WEBHOOK_TOKEN", raising=False)
    monkeypatch.setattr(route, "DEFAULT_DATABASE_PATH", db_path)

    class _Request:
        headers: dict[str, str] = {}

    return route.asaas_webhook(_Request(), {"event": "PAYMENT_RECEIVED", "payment": payment}).status_code


def test_failure_asks_asaas_to_resend_and_warns_owner_once(
    db_path: Path, evolution: _Evolution, monkeypatch: pytest.MonkeyPatch, database_down
) -> None:
    assert _webhook(db_path, monkeypatch, _payment()) == 500
    assert _webhook(db_path, monkeypatch, _payment()) == 500
    (alert,) = evolution.to(OWNER_WHATSAPP)
    assert "sem acesso liberado" in alert and PHONE in alert and "R$ 9,90" in alert and "pay_1" in alert

    database_down.undo()
    assert _webhook(db_path, monkeypatch, _payment()) == 200
    assert _days_left(db_path) == 30
    assert "Pagamento confirmado" in evolution.to(PHONE)[0]
    assert "Resolvido" in evolution.to(OWNER_WHATSAPP)[1]


def test_alert_is_repeated_until_the_owner_receives_it(db_path: Path, evolution: _Evolution, database_down) -> None:
    evolution.dead_phones.add(OWNER_WHATSAPP)
    asaas_webhook.release_payment(_payment(), db_path=db_path)
    evolution.dead_phones.clear()
    asaas_webhook.release_payment(_payment(), db_path=db_path)
    assert len(evolution.to(OWNER_WHATSAPP)) == 1


@pytest.mark.parametrize("reference", ["lotoia:inexistente:5565999990001", "lotoia:completo:123"])
def test_hopeless_payment_warns_owner_without_blocking_the_queue(
    db_path: Path, evolution: _Evolution, monkeypatch: pytest.MonkeyPatch, reference: str
) -> None:
    assert _webhook(db_path, monkeypatch, _payment(reference=reference)) == 200
    assert "confira o pagamento no Asaas" in evolution.to(OWNER_WHATSAPP)[0]


def test_owner_knows_when_the_client_did_not_get_the_message(db_path: Path, evolution: _Evolution) -> None:
    evolution.dead_phones.add(PHONE)
    asaas_webhook.release_payment(_payment(), db_path=db_path)
    assert _days_left(db_path) == 30
    assert "não recebeu o aviso" in evolution.to(OWNER_WHATSAPP)[0]


def test_plan_and_payment_are_saved_together(db_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Uma queda no meio não pode deixar o pagamento marcado como usado."""
    with monkeypatch.context() as patch:
        patch.setattr("lotoia.clients.repository.LotoiaClient.__init__", lambda self, **_: 1 / 0)
        assert asaas_webhook.activate_payment(_payment(), db_path=db_path)["status"] == "error"
    with get_session(db_path) as session:
        assert session.query(LotoiaClientPayment).count() == 0
    assert asaas_webhook.activate_payment(_payment(), db_path=db_path)["status"] == "ok"


def test_recovery_releases_only_what_is_missing(
    db_path: Path, evolution: _Evolution, monkeypatch: pytest.MonkeyPatch
) -> None:
    asaas_webhook.release_payment(_payment("pay_done"), db_path=db_path)
    others = [_payment(f"other_{n}", reference="") for n in range(120)]
    calls = _asaas(
        monkeypatch,
        [*others, _payment("pay_done"), _payment("pay_refunded", status="REFUNDED"), _payment("pay_lost")],
    )
    assert recover_payments(db_path, today=TODAY) == {"recovered": 1, "failed": 0}
    assert _days_left(db_path) == 60
    assert recover_payments(db_path, today=TODAY) == {"recovered": 0, "failed": 0}
    assert [call["offset"] for call in calls] == [0, 100, 0, 100]
    assert calls[0]["paymentDate[ge]"] == "2027-01-13"
    assert evolution.to(OWNER_WHATSAPP) == []


def test_recovery_never_looks_before_the_clients_were_erased(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _asaas(monkeypatch, [])
    recover_payments(db_path, today=date(2027, 1, 2))
    assert calls[0]["paymentDate[ge]"] == "2026-12-31"


def test_paguei_tells_the_client_and_the_owner_about_the_failure(
    db_path: Path, evolution: _Evolution, database_down
) -> None:
    flow = SubscriptionFlow(PHONE, client=None, db_path=db_path)
    assert flow._activate(_payment())["message"] == ACTIVATION_FAILED_MESSAGE
    assert len(evolution.to(OWNER_WHATSAPP)) == 1
