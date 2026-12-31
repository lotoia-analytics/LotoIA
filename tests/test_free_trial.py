"""Teste grátis de 1 dia: um por número, saldo próprio, encerramento e passagem para o plano pago."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from random import Random

import pytest

from lotoia.clients.free_trial import close_finished_trials, is_trial_request
from lotoia.clients.repository import ClientRepository
from lotoia.clients.whatsapp_state_repository import WhatsAppStateRepository
from lotoia.clients.whatsapp_service import deliver_whatsapp_webhook
from lotoia.database.contest_repository import ContestRepository
from lotoia.database.database import LotoiaClient, create_database, get_session

PHONE = "556599990001"  # celular sem o nono dígito, como o WhatsApp costuma mostrar
NEW_PHONE = "5511988887777"
DRAW = [f"{number:02d}" for number in range(1, 16)]


class _Evolution:
    last_error_message = ""

    def __init__(self, *, ok: bool = True) -> None:
        self.ok = ok
        self.sent: list[str] = []

    def send_image(self, phone: str, image_url: str, caption: str) -> bool:
        return self.send_text(phone, caption)

    def send_text(self, phone: str, message: str) -> bool:
        if self.ok:
            self.sent.append(message)
        return self.ok

    def send_menu_bundle(self, phone: str, menu_bundle: dict) -> bool:
        return self.send_text(phone, str(menu_bundle.get("text_fallback") or ""))


def _save_contest(db_path: Path, contest: int) -> None:
    ContestRepository(db_path).save_official_history_contest(
        {"concurso": contest, "data": "22/12/2026", "dezenas": DRAW}
    )


@pytest.fixture
def db_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "lotoia.db"
    create_database(path)
    _save_contest(path, 3860)
    # O concurso alvo depende da hora do pedido; aqui o relógio dele fica parado.
    monkeypatch.setattr(
        "lotoia.clients.draw_schedule._now", lambda: datetime(2026, 12, 23, 12, tzinfo=UTC)
    )
    monkeypatch.setattr(
        "lotoia.clients.whatsapp_service.generate_ranked_games",
        lambda *, total_games, seed, **_: [
            {"numbers": sorted(Random(seed + n).sample(range(1, 26), 15)) if n else list(range(1, 16))}
            for n in range(total_games)
        ],
    )
    # Quem pede o teste já recebeu a apresentação; NEW_PHONE nunca falou com o bot.
    WhatsAppStateRepository(path).claim_first_contact(PHONE)
    return path


_counter = iter(range(10_000))


def _say(db_path: Path, text: str, phone: str = PHONE) -> tuple[dict, list[str]]:
    evolution = _Evolution()
    payload = {
        "data": {
            "key": {"remoteJid": f"{phone}@s.whatsapp.net", "id": f"trial-{next(_counter)}"},
            "message": {"conversation": text},
        }
    }
    return deliver_whatsapp_webhook(payload, db_path=db_path, evolution_client=evolution), evolution.sent


def _close(db_path: Path, *, hours: float, evolution: _Evolution | None = None, sync=lambda _: None):
    evolution = evolution or _Evolution()
    summary = close_finished_trials(
        db_path=db_path,
        evolution_client=evolution,
        sync_results=sync,
        now=datetime.now(UTC) + timedelta(hours=hours),
    )
    return summary, evolution.sent


@pytest.mark.parametrize(
    "text",
    ["TESTE", "teste", " Teste! ", "*TESTE*", "TESTE LotoIA", "teste lotoia!", "Quero o teste grátis da LotoIA", "oi, quero fazer um teste loto ia"],
)
def test_trial_request_phrases(text: str) -> None:
    assert is_trial_request(text)


@pytest.mark.parametrize(
    "text", ["fiz um teste", "teste 123", "vou fazer o teste amanhã", "fiz um teste da LotoIA ontem", "teste de lotofácil", "o teste LotoIA falhou?"]
)
def test_other_phrases_do_not_start_trial(text: str) -> None:
    assert not is_trial_request(text)


@pytest.mark.parametrize("first", ["oi", "bom dia", "teste", "TESTE LotoIA", "Olá, quero conhecer a LotoIA"])
def test_first_message_gets_the_welcome_and_then_teste_starts_the_trial(db_path: Path, first: str) -> None:
    result, sent = _say(db_path, first, phone=NEW_PHONE)
    assert "trial_started" not in result
    assert len(sent) == 1 and "bem-vindo(a)" in sent[0] and "*TESTE*" in sent[0]

    result, sent = _say(db_path, "teste", phone=NEW_PHONE)
    assert result["trial_started"] is True
    assert len(result["games"]) == 2
    assert "bem-vindo(a)" not in sent[0]


def test_sentence_with_teste_does_not_start_trial(db_path: Path) -> None:
    result, sent = _say(db_path, "fiz um teste ontem")
    assert result["status"] == "ignored"
    assert sent == []


def test_trial_delivers_two_games_and_no_more(db_path: Path) -> None:
    result, sent = _say(db_path, "TESTE LotoIA")
    assert result["trial_started"] is True
    assert [len(game["numbers"]) for game in result["games"]] == [15, 15]
    assert "2 jogos de 15 dezenas para o concurso 3861" in sent[0]

    assert "já recebeu os 2 jogos" in _say(db_path, "olá")[1][0]
    assert _say(db_path, "1")[0]["error_code"] == "DAILY_LIMIT_REACHED"
    assert _say(db_path, "5x20D")[0]["error_code"] == "FORMAT_NOT_ALLOWED"


def test_games_asked_after_the_draw_are_for_the_next_contest(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "lotoia.clients.draw_schedule._now", lambda: datetime(2026, 12, 24, 0, 30, tzinfo=UTC)
    )
    assert "concurso 3862" in _say(db_path, "TESTE LotoIA")[1][0]


def test_repeated_request_does_not_restart_trial(db_path: Path) -> None:
    _say(db_path, "TESTE LotoIA")
    again, _ = _say(db_path, "TESTE LotoIA")
    with_ninth_digit, _ = _say(db_path, "TESTE LotoIA", phone="5565999990001")
    assert "games" not in again
    assert "games" not in with_ninth_digit


def test_generation_failure_gives_the_trial_back(db_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(
            "lotoia.clients.whatsapp_service.generate_ranked_games",
            lambda **_: (_ for _ in ()).throw(RuntimeError("falhou")),
        )
        assert _say(db_path, "TESTE LotoIA")[0]["error_code"] == "GENERATION_ERROR"
    assert _say(db_path, "TESTE LotoIA")[0].get("trial_started") is True


def test_former_subscriber_cannot_start_trial(db_path: Path) -> None:
    ClientRepository(db_path).activate_client(phone=PHONE, plan="completo", valor_pago=9.90)
    with get_session(db_path) as session:
        session.query(LotoiaClient).one().data_expiracao = datetime.now(UTC) - timedelta(days=30)
        session.commit()
    assert _say(db_path, "TESTE LotoIA")[0]["error_code"] == "TRIAL_UNAVAILABLE"


def test_trial_closes_after_24h_only_with_the_result(db_path: Path) -> None:
    _say(db_path, "TESTE LotoIA")
    assert _close(db_path, hours=23)[0] == {"closed": 0, "waiting_result": 0, "failed": 0}
    assert _close(db_path, hours=25)[0]["waiting_result"] == 1

    failed, _ = _close(
        db_path, hours=25, evolution=_Evolution(ok=False), sync=lambda path: _save_contest(path, 3861)
    )
    assert failed["failed"] == 1

    summary, sent = _close(db_path, hours=25)
    assert summary["closed"] == 1
    assert "Jogo 01: 15 acertos 🏆" in sent[0]
    assert "Para assinar por R$9,90 por mês, responda *ASSINAR*" in sent[0]
    assert _close(db_path, hours=26) == ({"closed": 0, "waiting_result": 0, "failed": 0}, [])


def test_trial_closes_without_result_after_wait_limit(db_path: Path) -> None:
    _say(db_path, "TESTE LotoIA")
    summary, sent = _close(db_path, hours=24 * 7)
    assert summary["closed"] == 1
    assert "terminou" in sent[0]


def test_ended_trial_goes_quiet_and_does_not_repeat(db_path: Path) -> None:
    _say(db_path, "TESTE LotoIA")
    _save_contest(db_path, 3861)
    _close(db_path, hours=25)
    assert _say(db_path, "bom dia")[0]["status"] == "ignored"
    assert _say(db_path, "TESTE LotoIA")[0]["error_code"] == "TRIAL_UNAVAILABLE"
    assert _say(db_path, "LotoIA")[0]["error_code"] == "TRIAL_ENDED"


def test_payment_turns_trial_into_full_plan(db_path: Path) -> None:
    _say(db_path, "TESTE LotoIA")
    # No site a pessoa digita o celular com o nono dígito.
    client = ClientRepository(db_path).activate_client(
        phone="65999990001", plan="completo", valor_pago=9.90, name="Ana"
    )
    with get_session(db_path) as session:
        assert session.query(LotoiaClient).count() == 1
    expires = client["data_expiracao"]
    expires = expires if expires.tzinfo else expires.replace(tzinfo=UTC)
    assert client["plan"] == "completo"
    assert timedelta(days=29) < expires - datetime.now(UTC) <= timedelta(days=30)

    result, _ = _say(db_path, "olá")
    assert result["status"] == "menu"
    assert ClientRepository(db_path).get_client_status(PHONE)["saldo_hoje"] == 30
    assert _close(db_path, hours=48)[0]["closed"] == 0
