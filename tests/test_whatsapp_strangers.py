"""O bot só fala em particular; quem não é cliente recebe as boas-vindas uma vez."""

from __future__ import annotations

from pathlib import Path

import pytest

from lotoia.clients.constants import WELCOME_IMAGE_URL
from lotoia.clients.evolution_client import EvolutionApiClient
from lotoia.clients.repository import ClientRepository
from lotoia.clients.whatsapp_service import deliver_whatsapp_webhook


class _Evolution:
    last_error_message = ""
    image_works = True

    def __init__(self) -> None:
        self.images: list[str] = []
        self.sent: list[tuple[str, str]] = []

    def send_image(self, phone: str, image_url: str, caption: str) -> bool:
        self.images.append(image_url)
        return self.image_works and self.send_text(phone, caption)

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
    assert "*TESTE*" in welcome
    assert "responda *ASSINAR*" in welcome


def test_subscriber_greeting_still_gets_menu(db_path: Path) -> None:
    result, evolution = _receive(db_path, "5511999999999@s.whatsapp.net", "olá", "c-ola")
    assert result["status"] == "menu"
    assert "LotoIA" in evolution.sent[0][1]


BOT_JID = "5566996870388@s.whatsapp.net"
HIDDEN_JID = "69385314111689@lid"


def _receive_hidden(db_path: Path, text: str, message_id: str, **key: str) -> tuple[dict, _Evolution]:
    evolution = _Evolution()
    payload = {
        "event": "messages.upsert",
        "sender": BOT_JID,
        "data": {
            "key": {"remoteJid": HIDDEN_JID, "fromMe": False, "id": message_id, **key},
            "message": {"conversation": text},
        },
    }
    return deliver_whatsapp_webhook(payload, db_path=db_path, evolution_client=evolution), evolution


def test_hidden_number_is_answered_in_its_own_chat_not_the_bots(db_path: Path) -> None:
    _, evolution = _receive_hidden(db_path, "oi", "h1")
    assert [phone for phone, _ in evolution.sent] == [HIDDEN_JID]
    assert "bem-vindo(a)" in evolution.sent[0][1]
    result, evolution = _receive_hidden(db_path, "tudo bem?", "h2")
    assert result["status"] == "ignored" and evolution.sent == []


@pytest.mark.parametrize("field", ["remoteJidAlt", "senderPn"])
def test_hidden_number_uses_the_phone_when_it_comes(db_path: Path, field: str) -> None:
    _, evolution = _receive_hidden(db_path, "oi", f"alt-{field}", **{field: "5511888887777@s.whatsapp.net"})
    assert [phone for phone, _ in evolution.sent] == ["5511888887777"]


@pytest.mark.parametrize("text", ["TESTE LotoIA", "assinar"])
def test_hidden_number_is_never_registered(db_path: Path, text: str) -> None:
    _, first = _receive_hidden(db_path, text, f"cad1-{text}")
    assert "bem-vindo(a)" in first.sent[0][1]
    _, evolution = _receive_hidden(db_path, text, f"cad2-{text}")
    assert evolution.sent[0][0] == HIDDEN_JID
    assert "não me mostrou o seu número" in evolution.sent[0][1]
    assert ClientRepository(db_path).get_by_phone("69385314111689") is None


def test_failed_welcome_is_sent_on_the_next_message(db_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("lotoia.clients.whatsapp_service.time.sleep", lambda _: None)
    monkeypatch.setattr(_Evolution, "send_text", lambda *_: False)
    result, _ = _receive(db_path, "5511888887777@s.whatsapp.net", "oi", "f1")
    assert result["delivered"] is False
    monkeypatch.undo()
    result, evolution = _receive(db_path, "5511888887777@s.whatsapp.net", "oi", "f2")
    assert result["delivered"] is True and len(evolution.sent) == 1


def test_evolution_keeps_the_hidden_number_suffix(monkeypatch: pytest.MonkeyPatch) -> None:
    client = EvolutionApiClient(base_url="http://evolution", api_key="k", instance="i")
    bodies: list[dict] = []
    monkeypatch.setattr(client, "_post_json", lambda url, body, headers: bodies.append(body) or True)
    assert client.send_text(HIDDEN_JID, "oi")
    assert bodies[0]["number"] == HIDDEN_JID


def test_welcome_carries_the_logo_and_falls_back_to_text(db_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, evolution = _receive(db_path, "5511888887777@s.whatsapp.net", "oi", "logo-1")
    assert evolution.images == [WELCOME_IMAGE_URL]
    assert (Path(__file__).parents[1] / "lotoia-landing/public" / WELCOME_IMAGE_URL.rsplit("/", 1)[-1]).is_file()

    monkeypatch.setattr(_Evolution, "image_works", False)
    result, evolution = _receive(db_path, "5511777776666@s.whatsapp.net", "oi", "logo-2")
    assert result["delivered"] is True
    assert len(evolution.sent) == 1 and "bem-vindo(a)" in evolution.sent[0][1]


def test_evolution_sends_the_image_with_caption(monkeypatch: pytest.MonkeyPatch) -> None:
    client = EvolutionApiClient(base_url="http://evolution", api_key="k", instance="i")
    calls: list[tuple[str, dict]] = []
    monkeypatch.setattr(client, "_post_json", lambda url, body, headers, **_: calls.append((url, body)) or True)
    assert client.send_image("5511888887777", WELCOME_IMAGE_URL, "Olá")
    url, body = calls[0]
    assert url == "http://evolution/message/sendMedia/i"
    assert (body["mediatype"], body["media"], body["caption"]) == ("image", WELCOME_IMAGE_URL, "Olá")
