"""O bot só fala em particular; quem não é cliente recebe as boas-vindas uma vez."""

from __future__ import annotations

from pathlib import Path

import pytest

from lotoia.clients.repository import ClientRepository
from lotoia.clients.whatsapp_service import deliver_whatsapp_webhook


class _Evolution:
    last_error_message = ""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    def send_text(self, phone: str, message: str) -> bool:
        self.sent.append((phone, message))
        return True

    def send_menu_bundle(self, phone: str, menu_bundle: dict) -> bool:
        return self.send_text(phone, str(menu_bundle.get("text_fallback") or ""))


def _receive(db_path: Path, jid: str, text: str, message_id: str) -> tuple[dict, _Evolution]:
    evolution = _Evolution()
    payload = {
        "event": "messages.upsert",
        "data": {
            "key": {"remoteJid": jid, "fromMe": False, "id": message_id},
            "message": {"conversation": text},
        },
    }
    return deliver_whatsapp_webhook(payload, db_path=db_path, evolution_client=evolution), evolution


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    path = tmp_path / "lotoia.db"
    ClientRepository(path).activate_client(
        phone="5511999999999", plan="completo", valor_pago=9.90, name="Ana"
    )
    return path


@pytest.mark.parametrize("jid", ["120363041234567890@g.us", "status@broadcast", "120363@newsletter"])
def test_groups_and_broadcasts_are_ignored(db_path: Path, jid: str) -> None:
    result, evolution = _receive(db_path, jid, "LotoIA resultado", f"g-{jid}")
    assert result["status"] == "ignored"
    assert evolution.sent == []


@pytest.mark.parametrize("text", ["bom dia", "olá", "vou pagar 1500 amanhã", "resultado"])
def test_stranger_is_welcomed_only_once(db_path: Path, text: str) -> None:
    jid = "5511888887777@s.whatsapp.net"
    _, first = _receive(db_path, jid, text, f"s1-{text}")
    assert len(first.sent) == 1
    assert "bem-vindo(a)" in first.sent[0][1]
    assert "https://www.lotoia.chat" in first.sent[0][1]

    result, second = _receive(db_path, jid, text, f"s2-{text}")
    assert result["status"] == "ignored"
    assert second.sent == []


def test_welcome_is_not_repeated_without_the_ninth_digit(db_path: Path) -> None:
    _receive(db_path, "5511988887777@s.whatsapp.net", "oi", "n1")
    result, evolution = _receive(db_path, "551188887777@s.whatsapp.net", "tudo bem?", "n2")
    assert result["status"] == "ignored"
    assert evolution.sent == []


def test_message_without_text_gets_no_welcome(db_path: Path) -> None:
    result, evolution = _receive(db_path, "5511888887777@s.whatsapp.net", "", "vazio")
    assert result["status"] == "ignored"
    assert evolution.sent == []


def test_stranger_asking_for_games_gets_welcome(db_path: Path) -> None:
    _, evolution = _receive(db_path, "5511888887777@s.whatsapp.net", "10 jogos lotofácil", "pedido")
    assert "bem-vindo(a)" in evolution.sent[0][1]


@pytest.mark.parametrize("text", ["Quero saber da LotoIA", "tem lotofácil?", "loto facil"])
def test_stranger_with_keyword_gets_welcome(db_path: Path, text: str) -> None:
    _, evolution = _receive(db_path, "5511888887777@s.whatsapp.net", text, f"k-{text}")
    assert len(evolution.sent) >= 1
    welcome = evolution.sent[0][1]
    assert "bem-vindo(a)" in welcome
    assert "https://www.lotoia.chat" in welcome
    assert "*TESTE LotoIA*" in welcome
    assert "responda *ASSINAR*" in welcome


def test_subscriber_greeting_still_gets_menu(db_path: Path) -> None:
    result, evolution = _receive(db_path, "5511999999999@s.whatsapp.net", "olá", "c-ola")
    assert result["status"] == "menu"
    assert "LotoIA" in evolution.sent[0][1]
