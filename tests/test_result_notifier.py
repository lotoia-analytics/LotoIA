"""Envio automático dos acertos: quem recebe, o que recebe e uma vez só."""

from __future__ import annotations

import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from lotoia.clients import result_notifier
from lotoia.clients.constants import TRIAL_LINK
from lotoia.clients.free_trial import close_finished_trials, start_trial
from lotoia.clients.repository import ClientRepository
from lotoia.clients.result_notifier import notify_contest_results
from lotoia.database.contest_repository import ContestRepository
from lotoia.database.database import LotoiaClient, LotoiaClientGeneration, create_database, get_session
from lotoia.ingestion import auto_sync

PHONE = "5565999990001"
NINE_HITS = [*range(1, 10), *range(16, 22)]
FOURTEEN_HITS = [*range(1, 15), 25]


class _Evolution:
    def __init__(self, *, ok: bool = True) -> None:
        self.ok = ok
        self.sent: list[tuple[str, str]] = []

    def send_text(self, phone: str, message: str) -> bool:
        if self.ok:
            self.sent.append((phone, message))
        return self.ok


def _draw(db_path: Path, contest: int = 3861, prizes: dict[int, float] | None = None) -> None:
    ContestRepository(db_path).save_official_history_contest(
        {
            "concurso": contest,
            "data": "22/12/2026",
            "dezenas": [f"{n:02d}" for n in range(1, 16)],
            "metadata_json": {
                "listaRateioPremio": [
                    {"faixa": 16 - hits, "valorPremio": value} for hits, value in (prizes or {}).items()
                ]
            },
        }
    )


@pytest.fixture
def db_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(result_notifier, "SEND_PAUSE_SECONDS", 0)
    path = tmp_path / "lotoia.db"
    create_database(path)
    _draw(path, 3860)
    return path


def _subscriber(db_path: Path, phone: str = PHONE) -> int:
    client = ClientRepository(db_path).activate_client(phone=phone, plan="completo", valor_pago=9.90)
    return int(client["id"])


def _order(
    db_path: Path, client_id: int, *games: list[int], phone: str = PHONE, contest: int = 3861, **extra
) -> None:
    ClientRepository(db_path).log_client_generation(
        client_id=client_id,
        phone=phone,
        formato=15,
        quantidade=len(games),
        jogos=[{"numbers": game} for game in games],
        concurso_alvo=contest,
        **extra,
    )


def _notify(db_path: Path, evolution: _Evolution | None = None, now: datetime | None = None) -> list[str]:
    evolution = evolution or _Evolution()
    notify_contest_results(db_path=db_path, evolution_client=evolution, now=now)
    return [message for _, message in evolution.sent]


def _expire(db_path: Path) -> None:
    with get_session(db_path) as session:
        session.query(LotoiaClient).one().data_expiracao = datetime.now(UTC) - timedelta(hours=1)
        session.commit()


def test_subscriber_without_prize_gets_hits_once_when_the_result_is_out(db_path: Path) -> None:
    _order(db_path, _subscriber(db_path), NINE_HITS)
    assert _notify(db_path) == []

    _draw(db_path)
    (message,) = _notify(db_path)
    assert "Jogo 01: 9 acertos" in message
    assert "nova chance" in message
    assert "Tente a sorte novamente" in message
    assert "Assine" not in message
    assert _notify(db_path) == []


def test_trial_gets_hits_and_invitation_before_it_ends(db_path: Path) -> None:
    client = start_trial(PHONE, db_path=db_path)
    _order(db_path, int(client["id"]), NINE_HITS, FOURTEEN_HITS)
    _draw(db_path)
    message, share_text = _notify(db_path, now=datetime.now(UTC) + timedelta(hours=2))
    assert "Jogo 01: 9 acertos\nJogo 02: 14 acertos 🏆" in message
    assert "valor do prêmio ainda não foi divulgado" in message
    assert "R$" not in share_text
    assert "1 jogo premiado" in message
    assert "Para assinar por R$9,90 por mês, responda *ASSINAR*" in message

    evolution = _Evolution()
    close_finished_trials(
        db_path=db_path, evolution_client=evolution, now=datetime.now(UTC) + timedelta(hours=25)
    )
    ((_, ending),) = evolution.sent
    assert "terminou" in ending
    assert "acertos" not in ending


def test_trial_closed_with_its_hits_is_not_notified_again(db_path: Path) -> None:
    client = start_trial(PHONE, db_path=db_path)
    _order(db_path, int(client["id"]), NINE_HITS)
    _draw(db_path)
    _expire(db_path)
    evolution = _Evolution()
    close_finished_trials(db_path=db_path, evolution_client=evolution)
    assert "9 acertos" in evolution.sent[0][1]
    assert _notify(db_path) == []


def test_expired_subscriber_is_invited_to_subscribe(db_path: Path) -> None:
    _order(db_path, _subscriber(db_path), NINE_HITS)
    _draw(db_path)
    _expire(db_path)
    (message,) = _notify(db_path)
    assert "Para assinar por" in message
    assert "Tente a sorte novamente" not in message


def test_two_orders_keep_the_numbering_the_client_received(db_path: Path) -> None:
    client_id = _subscriber(db_path)
    _order(db_path, client_id, NINE_HITS)
    _order(db_path, client_id, FOURTEEN_HITS)
    _draw(db_path)
    message, _ = _notify(db_path, now=datetime.now(UTC) + timedelta(hours=2))
    assert message.count("Pedido de ") == 2
    assert "Jogo 01: 9 acertos" in message
    assert "Jogo 01: 14 acertos 🏆" in message


def test_winner_gets_the_prize_value_and_a_text_to_forward(db_path: Path) -> None:
    sixteen_with_eleven = [*range(1, 12), *range(16, 21)]
    _order(db_path, _subscriber(db_path), FOURTEEN_HITS, sixteen_with_eleven, NINE_HITS)
    _draw(db_path, prizes={11: 7.0, 12: 14.0, 13: 35.0, 14: 1658.19})
    message, share_text = _notify(db_path)
    assert "Jogo 01: 14 acertos 🏆 R$ 1.658,19" in message
    assert "Jogo 02: 11 acertos 🏆 R$ 35,00" in message
    assert "Parabéns!* Você teve 2 jogos premiados" in message
    assert "Valor do prêmio: R$ 1.693,19" in message
    assert "14 acertos" in share_text and "R$ 1.693,19" in share_text
    assert TRIAL_LINK in share_text
    assert _notify(db_path) == []


def test_winner_waits_up_to_one_hour_for_the_prize_value(db_path: Path) -> None:
    other = "5565999990002"
    _order(db_path, _subscriber(db_path), FOURTEEN_HITS)
    _order(db_path, _subscriber(db_path, other), NINE_HITS, phone=other)
    _draw(db_path)
    start = datetime.now(UTC)
    (message,) = _notify(db_path, now=start)
    assert "Seu melhor jogo fez 9 acertos" in message

    _draw(db_path)  # Gravar de novo o mesmo resultado não recomeça a espera.
    assert _notify(db_path, now=start + timedelta(minutes=50)) == []
    message, _ = _notify(db_path, now=start + timedelta(minutes=61))
    assert "valor do prêmio ainda não foi divulgado" in message
    assert _notify(db_path, now=start + timedelta(minutes=70)) == []


def test_winner_gets_one_notice_when_the_value_comes_in_time(db_path: Path) -> None:
    _order(db_path, _subscriber(db_path), FOURTEEN_HITS)
    _draw(db_path)
    start = datetime.now(UTC)
    assert _notify(db_path, now=start) == []
    _draw(db_path, prizes={14: 1658.19})
    message, _ = _notify(db_path, now=start + timedelta(minutes=30))
    assert "Valor do prêmio: R$ 1.658,19" in message


def test_trial_with_a_prize_ends_only_after_the_value(db_path: Path) -> None:
    client = start_trial(PHONE, db_path=db_path)
    _order(db_path, int(client["id"]), FOURTEEN_HITS)
    _draw(db_path)
    _expire(db_path)
    evolution = _Evolution()
    assert close_finished_trials(db_path=db_path, evolution_client=evolution)["waiting_result"] == 1
    assert _notify(db_path) == evolution.sent == []
    _draw(db_path, prizes={14: 1658.19})
    assert close_finished_trials(db_path=db_path, evolution_client=evolution)["closed"] == 1
    assert "R$ 1.658,19" in evolution.sent[0][1]
    assert _notify(db_path) == []


def test_failed_send_is_retried_and_does_not_block_others(db_path: Path) -> None:
    other = "5565999990002"
    _order(db_path, _subscriber(db_path), NINE_HITS)
    _order(db_path, _subscriber(db_path, other), NINE_HITS, phone=other)
    _draw(db_path)
    failing = _Evolution(ok=False)
    assert notify_contest_results(db_path=db_path, evolution_client=failing) == {"sent": 0, "failed": 2}
    assert len(_notify(db_path)) == 2


def test_old_orders_and_messenger_orders_are_left_out(db_path: Path) -> None:
    client_id = _subscriber(db_path)
    _order(db_path, client_id, NINE_HITS)
    with get_session(db_path) as session:
        session.query(LotoiaClientGeneration).one().created_at = datetime.now(UTC) - timedelta(days=8)
        session.commit()
    _order(db_path, client_id, NINE_HITS, contest=3860, channel="messenger")
    _draw(db_path)
    assert _notify(db_path) == []


def test_delivery_runs_after_a_check_even_when_the_sync_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    class _Repository:
        backend = "postgresql"

        def __init__(self, _: Path) -> None: ...

    class _BrokenSync:
        def __init__(self, *_: object) -> None: ...

        def tick(self) -> list[int]:
            raise RuntimeError("fora do ar")

    monkeypatch.setattr(auto_sync, "ContestRepository", _Repository)
    monkeypatch.setattr(auto_sync, "ResultSyncService", lambda **_: None)
    monkeypatch.setattr(auto_sync, "ResultAutoSync", _BrokenSync)
    stop = threading.Event()
    delivered: list[Path] = []

    def _after(path: Path) -> None:
        delivered.append(path)
        stop.set()

    thread = auto_sync.start_result_auto_sync(stop, db_path=Path("x.db"), after_check=_after)
    thread.join(timeout=5)
    assert delivered == [Path("x.db")]
