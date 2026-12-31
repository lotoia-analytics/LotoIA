"""Assinatura dentro do WhatsApp: ASSINAR, nome, CPF, PIX e liberação."""

from __future__ import annotations

import logging
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from lotoia.clients.asaas_client import AsaasClient, AsaasError
from lotoia.clients.asaas_webhook import process_asaas_webhook
from lotoia.clients.cpf_cnpj import is_valid_cpf_cnpj
from lotoia.clients.repository import ClientRepository
from lotoia.clients.whatsapp_service import deliver_whatsapp_webhook
from lotoia.database.database import LotoiaClient, WhatsAppConversationState, create_database, get_session

PHONE = "556599990001"  # celular sem o nono dígito, como o WhatsApp costuma mostrar
CPF = "52998224725"


class _Evolution:
    last_error_message = ""

    def __init__(self) -> None:
        self.sent: list[str] = []

    def send_image(self, phone: str, image_url: str, caption: str) -> bool:
        return self.send_text(phone, caption)

    def send_text(self, phone: str, message: str) -> bool:
        self.sent.append(message)
        return True

    def send_menu_bundle(self, phone: str, menu_bundle: dict) -> bool:
        return self.send_text(phone, str(menu_bundle.get("text_fallback") or ""))


class _FakeAsaas:
    """Responde como a API do Asaas, sem rede."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict | None]] = []
        self.payments: dict[str, dict] = {}
        self.fail = False

    def request(self, client: AsaasClient, method: str, path: str, body: dict | None = None) -> dict:
        self.calls.append((method, path, body))
        if self.fail:
            raise AsaasError("POST status=400 codes=invalid_customer")
        if path == "/customers":
            return {"id": "cus_1"}
        if path == "/payments":
            payment_id = f"pay_{len(self.payments) + 1:016d}"
            self.payments[payment_id] = {"id": payment_id, "status": "PENDING", **(body or {})}
            return self.payments[payment_id]
        payment_id = path.split("/")[2]
        if path.endswith("/pixQrCode"):
            return {"payload": f"PIX-{payment_id}", "expirationDate": "2036-01-01 23:59:59"}
        return self.payments[payment_id]


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    path = tmp_path / "lotoia.db"
    create_database(path)
    return path


@pytest.fixture(autouse=True)
def asaas(monkeypatch: pytest.MonkeyPatch) -> _FakeAsaas:
    fake = _FakeAsaas()
    monkeypatch.setenv("ASAAS_API_KEY", "test-key")
    monkeypatch.setattr(AsaasClient, "_request", lambda self, *args: fake.request(self, *args))
    monkeypatch.setattr("lotoia.clients.asaas_webhook._resolve_customer_name", lambda payment: "Maria da Silva")
    return fake


_counter = iter(range(10_000))


def _say(db_path: Path, text: str, phone: str = PHONE) -> list[str]:
    evolution = _Evolution()
    payload = {
        "data": {
            "key": {"remoteJid": f"{phone}@s.whatsapp.net", "id": f"sub-{next(_counter)}"},
            "message": {"conversation": text},
        }
    }
    deliver_whatsapp_webhook(payload, db_path=db_path, evolution_client=evolution)
    return evolution.sent


def _days_left(db_path: Path) -> int:
    return int((ClientRepository(db_path).get_client_status(PHONE) or {}).get("dias_restantes") or 0)


def test_whole_conversation_until_the_plan_is_active(db_path: Path, asaas: _FakeAsaas) -> None:
    assert "nome completo" in _say(db_path, "ASSINAR")[0]
    assert "nome completo" in _say(db_path, "Maria")[0]
    assert "CPF" in _say(db_path, "Maria da Silva")[0]
    assert "não confere" in _say(db_path, "111.111.111-11")[0]
    instructions, code = _say(db_path, "529.982.247-25")
    assert "R$ 9,90" in instructions
    assert code == "PIX-pay_0000000000000001"

    customer, payment = asaas.calls[0][2], asaas.calls[1][2]
    assert customer["name"] == "Maria da Silva"
    assert customer["cpfCnpj"] == CPF
    assert customer["mobilePhone"] == "65999990001"
    assert payment["value"] == 9.90
    assert payment["externalReference"] == f"lotoia:completo:{PHONE}"

    assert "Ainda não recebi" in _say(db_path, "paguei")[0]
    asaas.payments["pay_0000000000000001"]["status"] = "RECEIVED"
    assert "Pagamento confirmado" in _say(db_path, "Já paguei!")[0]
    assert _days_left(db_path) == 30
    assert "já foi confirmado" in _say(db_path, "paguei")[0]
    assert _days_left(db_path) == 30


def test_same_payment_from_webhook_and_paguei_counts_once(db_path: Path, asaas: _FakeAsaas) -> None:
    _say(db_path, "assinar")
    _say(db_path, f"Maria da Silva, CPF {CPF}")
    payment = asaas.payments["pay_0000000000000001"]
    payment["status"] = "RECEIVED"
    evolution = _Evolution()
    for event in ("PAYMENT_CONFIRMED", "PAYMENT_RECEIVED"):
        process_asaas_webhook({"event": event, "payment": payment}, db_path=db_path, evolution_client=evolution)
    _say(db_path, "paguei")
    assert len(evolution.sent) == 1
    assert _days_left(db_path) == 30


def test_failed_activation_can_be_retried(db_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    payload = {
        "event": "PAYMENT_RECEIVED",
        "payment": {"id": "pay_retry", "value": 9.90, "externalReference": f"lotoia:completo:{PHONE}"},
    }
    with monkeypatch.context() as patch:
        def _down(**_: object) -> None:
            raise RuntimeError("banco fora do ar")

        patch.setattr("lotoia.clients.asaas_webhook.activate_client", _down)
        with pytest.raises(RuntimeError):
            process_asaas_webhook(payload, db_path=db_path, evolution_client=_Evolution())
    assert process_asaas_webhook(payload, db_path=db_path, evolution_client=_Evolution())["status"] == "ok"


def test_open_pix_is_sent_again_instead_of_a_second_charge(db_path: Path, asaas: _FakeAsaas) -> None:
    _say(db_path, "assinar")
    _say(db_path, f"Maria da Silva {CPF}")
    assert _say(db_path, "ASSINAR")[1] == "PIX-pay_0000000000000001"
    assert len(asaas.payments) == 1


def test_active_subscriber_renews_and_keeps_paid_days(db_path: Path, asaas: _FakeAsaas) -> None:
    ClientRepository(db_path).activate_client(phone=PHONE, plan="completo", valor_pago=9.90, name="Maria")
    first = _say(db_path, "quero renovar meu plano")[0]
    assert "entram depois" in first and "CPF" in first
    _say(db_path, CPF)
    asaas.payments["pay_0000000000000001"]["status"] = "RECEIVED"
    _say(db_path, "paguei")
    assert _days_left(db_path) == 60


@pytest.mark.parametrize(
    "text", ["renovar", "quero assinar", "vou assinar o contrato amanhã", "paguei", "cancelar", "Maria da Silva"]
)
def test_personal_conversations_get_only_the_welcome(db_path: Path, text: str) -> None:
    welcome = _say(db_path, text)
    assert len(welcome) == 1 and "bem-vindo(a)" in welcome[0]
    assert _say(db_path, text) == []


def test_form_expires_so_later_personal_messages_are_ignored(db_path: Path) -> None:
    _say(db_path, "assinar")
    with get_session(db_path) as session:
        row = session.get(WhatsAppConversationState, PHONE)
        row.updated_at = datetime.now(UTC) - timedelta(hours=3)
        session.commit()
    assert _say(db_path, "Maria da Silva") == []


def test_cancel_leaves_the_form(db_path: Path) -> None:
    _say(db_path, "assinar")
    assert "cancelada" in _say(db_path, "CANCELAR")[0]
    assert _say(db_path, "Maria da Silva") == []


def _form_name(db_path: Path) -> str:
    with get_session(db_path) as session:
        return session.get(WhatsAppConversationState, PHONE).form_name


def test_name_survives_a_restart_and_is_erased_after_the_pix(db_path: Path, asaas: _FakeAsaas) -> None:
    _say(db_path, "assinar")
    _say(db_path, "Maria da Silva")
    assert _form_name(db_path) == "Maria da Silva"
    # Um processo novo não tem nada na memória: só o banco pode responder pelo nome.
    code = (
        "import sys; from pathlib import Path\n"
        "from lotoia.clients.subscription import SubscriptionFlow\n"
        "print(SubscriptionFlow(sys.argv[1], client=None, db_path=Path(sys.argv[2]))._known_name())"
    )
    output = subprocess.run(
        [sys.executable, "-c", code, PHONE, str(db_path)], capture_output=True, text=True, check=True
    ).stdout
    assert "Maria da Silva" in output

    assert _say(db_path, CPF)[1].startswith("PIX-")
    assert asaas.calls[0][2]["name"] == "Maria da Silva"
    assert _form_name(db_path) == ""


def test_cancel_and_new_request_erase_the_name(db_path: Path) -> None:
    for leave in ("cancelar", "assinar"):
        _say(db_path, "assinar")
        _say(db_path, "Maria da Silva")
        _say(db_path, leave)
        assert _form_name(db_path) == ""


def test_asaas_failure_keeps_the_form_open(db_path: Path, asaas: _FakeAsaas) -> None:
    _say(db_path, "assinar")
    _say(db_path, "Maria da Silva")
    asaas.fail = True
    assert "Não consegui gerar" in _say(db_path, CPF)[0]
    asaas.fail = False
    assert _say(db_path, CPF)[1].startswith("PIX-")


def test_without_asaas_key_points_to_the_site(db_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ASAAS_API_KEY")
    assert "https://www.lotoia.chat" in _say(db_path, "assinar")[0]


def test_ended_trial_can_subscribe(db_path: Path) -> None:
    now = datetime.now(UTC)
    with get_session(db_path) as session:
        session.add(LotoiaClient(phone=PHONE, name="", plan="teste", formato_maximo=15, valor_pago=0.0,
                                 data_inicio=now, data_expiracao=now, status="expirado", channel="whatsapp"))
        session.commit()
    assert "responda *ASSINAR*" in _say(db_path, "lotoia")[0]
    assert "nome completo" in _say(db_path, "Assinar")[0]


def test_cpf_is_neither_stored_nor_logged(db_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    ClientRepository(db_path).activate_client(phone=PHONE, plan="completo", valor_pago=9.90, name="Maria")
    _say(db_path, "assinar")
    _say(db_path, CPF)
    _say(db_path, "529.982.247-25")  # repetido, já fora do formulário
    assert CPF not in caplog.text and "529.982" not in caplog.text
    data = b"".join(path.read_bytes() for path in db_path.parent.iterdir() if path.is_file())
    assert CPF.encode() not in data


@pytest.mark.parametrize(
    ("digits", "valid"),
    [(CPF, True), ("52998224724", False), ("11222333000181", True), ("11222333000180", False), ("123", False), ("", False)],
)
def test_cpf_cnpj_check_digits(digits: str, valid: bool) -> None:
    assert is_valid_cpf_cnpj(digits) is valid
