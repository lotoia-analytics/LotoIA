"""Bolões: cotas, dinheiro e o que cada participante recebe no WhatsApp."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from lotoia.clients.pool_sender import send_pool_messages
from lotoia.clients.whatsapp_service import process_whatsapp_webhook
from lotoia.database.contest_repository import ContestRepository
from lotoia.database.database import LotofacilOfficialHistory, get_session
from lotoia.operations.lot_checking import check_lot
from lotoia.operations.lot_creation import create_lot
from lotoia.operations import pools
from lotoia.operations.pools import (
    MAX_FAILURES,
    PoolError,
    clean_phone,
    ensure_pool_tables,
    member_share,
    quota_price,
)
from tests.panel.conftest import LATEST
from tests.panel.test_painel import LOGIN, client  # noqa: F401

NEXT = LATEST + 1
ANA = {"name": "Ana", "phone": "(65) 99999-0001", "quotas": 1}
BIA = {"name": "Bia", "phone": "65 99999-0002", "quotas": 2}


class _WhatsApp:
    def __init__(self, *, broken: tuple[str, ...] = ()) -> None:
        self.broken = broken
        self.sent: list[tuple[str, str]] = []

    def send_text(self, phone: str, message: str) -> bool:
        if phone in self.broken:
            return False
        self.sent.append((phone, message))
        return True


@pytest.fixture(autouse=True)
def before_the_draw(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sem isto, os testes mudariam de resultado na hora do sorteio de verdade."""
    monkeypatch.setattr(pools, "next_contest", lambda _: (NEXT, None))


@pytest.fixture
def pool(client: TestClient, db_path: Path) -> str:  # noqa: F811
    lot = create_lot(quantity=4, card_size=15, seed=2, db_path=db_path).lot_id
    client.post("/api/login", json=LOGIN)
    created = client.post("/api/pools", json={"name": " Bolão  Família ", "lot": lot, "quotas": 3, "min_quotas": 2}).json()
    assert (created["name"], created["cost"], created["price"]) == ("Família", 14.0, 4.67)
    return f"/api/pools/{created['id']}"


def _send(db_path: Path, whatsapp: _WhatsApp, now: datetime | None = None) -> dict[str, int]:
    return send_pool_messages(db_path, client=whatsapp, now=now, pause=0)


def _fill_and_close(client: TestClient, pool: str) -> dict:  # noqa: F811
    for person in (ANA, BIA):
        assert client.post(f"{pool}/members", json=person).status_code == 200
    client.post(f"{pool}/placed", json={})
    closed = client.post(f"{pool}/send", json={})
    assert closed.status_code == 200, closed.text
    return closed.json()


def _draw(db_path: Path, numbers: list[int], values: dict[int, float]) -> None:
    rows = [{"faixa": 16 - hits, "valorPremio": value} for hits, value in values.items()]
    ContestRepository(db_path).save_official_history_contest(
        {
            "concurso": NEXT,
            "data": "28/12/2026",
            "dezenas": [f"{n:02d}" for n in numbers],
            "metadata_json": {"listaRateioPremio": rows},
        }
    )


def test_money_never_leaves_the_pool_short() -> None:
    assert quota_price(10, 3) == 3.34 and quota_price(70, 10) == 7
    assert member_share(100, 1, 3) == 33.33 and member_share(0.29, 1, 1) == 0.29


def test_phone_is_a_brazilian_mobile() -> None:
    for typed in ("65 99999-0001", "+55 (65) 99999-0001", "065999990001", "6599990001"):
        assert clean_phone(typed) == "5565999990001"
    assert clean_phone("55 99999-0001") == "5555999990001"
    for wrong in ("", "99999-0001", "65 3333-0001", "1 202 555 0100 22"):
        with pytest.raises(PoolError):
            clean_phone(wrong)


def test_quotas_have_a_limit_and_an_owner(client: TestClient, pool: str) -> None:  # noqa: F811
    client.post(f"{pool}/members", json=ANA)
    assert client.post(f"{pool}/members", json={**BIA, "quotas": 3}).status_code == 422
    assert client.post(f"{pool}/members", json={**BIA, "phone": ANA["phone"]}).status_code == 422
    # Abaixo do mínimo de cotas, nada é enviado, mesmo com tudo apostado.
    assert "mínimo é de 2" in client.post(f"{pool}/send", json={}).json()["detail"]
    view = client.post(f"{pool}/members", json=BIA).json()
    assert (view["taken"], view["missing"]) == (3, 14.01)
    assert "registrou no app" in client.post(f"{pool}/send", json={}).json()["detail"]

    ana = view["members"][0]["id"]
    assert client.post(f"{pool}/members/{ana}", json={**ANA, "quotas": 2}).status_code == 422
    assert client.post(f"{pool}/members/{ana}/paid", json={"paid": True}).json()["missing"] == 9.34
    assert client.post(f"{pool}/members/{ana}/remove", json={}).json()["taken"] == 2


def test_free_quotas_stay_with_the_organizer(client: TestClient, pool: str, db_path: Path) -> None:  # noqa: F811
    client.post(f"{pool}/members", json=BIA)
    client.post(f"{pool}/placed", json={})
    closed = client.post(f"{pool}/send", json={}).json()
    assert (closed["closed"], closed["taken"], closed["price"]) == (True, 2, 4.67)
    whatsapp = _WhatsApp()
    _send(db_path, whatsapp)
    assert "2 de 3*" in whatsapp.sent[0][1] and "• Organizador: 1 cota" in whatsapp.sent[0][1]
    history = {person["name"]: person for person in client.get("/api/pools").json()["history"]}
    assert (history["Bia"]["spent"], history["Cotas livres, suas"]["spent"]) == (9.34, 4.67)
    assert client.post(f"{pool}/members", json=ANA).status_code == 422


def test_only_the_registered_cards_count(client: TestClient, pool: str, db_path: Path) -> None:  # noqa: F811
    client.post(f"{pool}/members", json=BIA)
    lot = client.get(f"/api/lots/{client.get(pool).json()['lot']}").json()
    for card in (2, 4):
        client.post(f"/api/lots/{lot['id']}/bets", json={"card": card, "placed": True})
    closed = client.post(f"{pool}/send", json={}).json()
    assert (closed["cards"], closed["cost"], closed["price"]) == (2, 7.0, 2.34)
    # Marcar outro cartão depois não muda o que o grupo recebeu.
    client.post(f"/api/lots/{lot['id']}/bets", json={"card": 1, "placed": True})
    whatsapp = _WhatsApp()
    _send(db_path, whatsapp)
    sent = [" ".join(f"{n:02d}" for n in card) in whatsapp.sent[0][1] for card in lot["all_cards"]]
    assert sent == [False, True, False, True]

    # O cartão 1 faz 15 acertos, mas não era do bolão.
    _draw(db_path, lot["all_cards"][0], {15: 1e6, 14: 100.0, 13: 35.0, 12: 14.0, 11: 7.0})
    check_lot(lot["id"], db_path)
    _send(db_path, whatsapp)
    assert "Cartão 01" not in whatsapp.sent[1][1] and client.get(pool).json()["best"] < 15


def test_nothing_is_sent_after_the_draw(
    client: TestClient, pool: str, monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:
    client.post(f"{pool}/members", json=BIA)
    client.post(f"{pool}/placed", json={})
    drawn = datetime.now(UTC) - timedelta(minutes=1)
    monkeypatch.setattr(pools, "next_contest", lambda _: (NEXT, drawn))
    refused = client.post(f"{pool}/send", json={})
    assert refused.status_code == 422 and "já foi sorteado" in refused.json()["detail"]


def test_showcase_reads_the_estimate(client: TestClient, pool: str, db_path: Path) -> None:  # noqa: F811
    assert client.get("/api/pools").json()["next"]["estimate"] is None
    with get_session(db_path) as session:
        session.get(LotofacilOfficialHistory, LATEST).metadata_json = json.dumps(
            {"valorEstimadoProximoConcurso": 1800000.0}
        )
        session.commit()
    upcoming = client.get("/api/pools").json()["next"]
    assert (upcoming["contest"], upcoming["estimate"]) == (NEXT, 1800000.0)


def test_minimum_fits_the_pool(client: TestClient, db_path: Path) -> None:  # noqa: F811
    lot = create_lot(quantity=1, card_size=15, seed=2, db_path=db_path).lot_id
    client.post("/api/login", json=LOGIN)
    for wrong in (0, 4):
        order = {"name": "Família", "lot": lot, "quotas": 3, "min_quotas": wrong}
        assert client.post("/api/pools", json=order).status_code == 422


def test_everyone_gets_the_bets_once_and_then_the_result(
    client: TestClient, pool: str, db_path: Path  # noqa: F811
) -> None:
    whatsapp = _WhatsApp()
    assert _send(db_path, whatsapp) == {"sent": 0, "failed": 0}
    closed = _fill_and_close(client, pool)
    lot = client.get(f"/api/lots/{closed['lot']}").json()
    assert _send(db_path, whatsapp)["sent"] == 2
    assert _send(db_path, whatsapp)["sent"] == 0
    assert [phone for phone, _ in whatsapp.sent] == ["5565999990001", "5565999990002"]
    message = whatsapp.sent[1][1]
    assert "Oi, Bia!" in message and "2 de 3*, R$ 9,34 (a pagar)" in message and "• Ana: 1 cota\n" in message
    for card in lot["all_cards"]:
        assert " ".join(f"{n:02d}" for n in card) in message
    assert client.post(f"{pool}/delete", json={}).status_code == 422
    assert client.post(f"{pool}/members/{closed['members'][0]['id']}/remove", json={}).status_code == 422

    # O resultado espera a conferência e, se houver prêmio, os valores.
    _draw(db_path, lot["all_cards"][0], {})
    assert _send(db_path, whatsapp)["sent"] == 0
    check_lot(lot["id"], db_path)
    assert _send(db_path, whatsapp)["sent"] == 0
    _draw(db_path, lot["all_cards"][0], {15: 1000.0, 14: 100.0, 13: 35.0, 12: 14.0, 11: 7.0})
    assert _send(db_path, whatsapp)["sent"] == 2 and _send(db_path, whatsapp)["sent"] == 0
    view = client.get(pool).json()
    assert view["prize"] >= 1000 and view["members"][0]["result"] == "enviado"
    assert "Cartão 01: 15 acertos" in whatsapp.sent[-1][1] and "Sua parte" in whatsapp.sent[-1][1]
    assert view["members"][1]["share"] == member_share(view["prize"], 2, 3)


def test_result_goes_without_the_value_after_an_hour(
    client: TestClient, pool: str, db_path: Path  # noqa: F811
) -> None:
    lot = client.get(f"/api/lots/{_fill_and_close(client, pool)['lot']}").json()
    whatsapp = _WhatsApp()
    _draw(db_path, lot["all_cards"][0], {})
    check_lot(lot["id"], db_path)
    assert _send(db_path, whatsapp, datetime.now(UTC) + timedelta(hours=2))["sent"] == 2
    assert "ainda não foi divulgado" in whatsapp.sent[0][1]


def test_failure_stops_and_a_new_number_sends_again(
    client: TestClient, pool: str, db_path: Path  # noqa: F811
) -> None:
    _fill_and_close(client, pool)
    whatsapp = _WhatsApp(broken=("5565999990002",))
    for _ in range(MAX_FAILURES + 2):
        _send(db_path, whatsapp)
    ana, bia = client.get(pool).json()["members"]
    assert (ana["bets"], bia["bets"], len(whatsapp.sent)) == ("enviado", "falhou", 1)
    assert client.post(f"{pool}/retry", json={}).json()["members"][1]["bets"] == "na_fila"

    fixed = {**BIA, "phone": "65 99999-0003"}
    assert client.post(f"{pool}/members/{bia['id']}", json=fixed).status_code == 200
    assert _send(db_path, whatsapp)["sent"] == 1 and whatsapp.sent[-1][0] == "5565999990003"


def test_lot_is_used_once_and_leaves_the_owners_account(
    client: TestClient, pool: str, db_path: Path  # noqa: F811
) -> None:
    _fill_and_close(client, pool)
    lot = client.get(pool).json()["lot"]
    assert client.post("/api/pools", json={"name": "Outro", "lot": lot, "quotas": 2, "min_quotas": 1}).status_code == 422
    assert client.get("/api/money").json()["months"] == []
    drawn = create_lot(quantity=1, card_size=15, target_contest=LATEST, seed=1, db_path=db_path).lot_id
    assert client.get("/api/pools").json()["lots"] == []
    assert client.post("/api/pools", json={"name": "Velho", "lot": drawn, "quotas": 2, "min_quotas": 1}).status_code == 422

    other = create_lot(quantity=1, card_size=15, seed=5, db_path=db_path).lot_id
    second = client.post("/api/pools", json={"name": "Outro", "lot": other, "quotas": 2, "min_quotas": 1}).json()
    assert [person["name"] for person in second["known"]] == ["Ana", "Bia"]
    assert client.post(f"/api/pools/{second['id']}/delete", json={}).json() == {"deleted": True}
    assert client.get(f"/api/pools/{second['id']}").status_code == 404


def test_bot_stays_out_of_the_friends_chat(client: TestClient, pool: str, db_path: Path) -> None:  # noqa: F811
    def says(text: str, message_id: str) -> dict:
        key = {"remoteJid": "556599990001@s.whatsapp.net", "fromMe": False, "id": message_id}
        payload = {"event": "messages.upsert", "data": {"key": key, "message": {"conversation": text}}}
        return process_whatsapp_webhook(payload, db_path=db_path)

    assert says("ganhamos na lotofácil?", "bolao-1").get("reason") != "pool_member"
    _fill_and_close(client, pool)
    assert says("ganhamos na lotofácil?", "bolao-2")["reason"] == "pool_member"


def test_friend_is_welcomed_once(client: TestClient, pool: str, db_path: Path) -> None:  # noqa: F811
    _fill_and_close(client, pool)

    def says(message_id: str) -> dict:
        key = {"remoteJid": "556599990001@s.whatsapp.net", "fromMe": False, "id": message_id}
        payload = {"event": "messages.upsert", "data": {"key": key, "message": {"conversation": "ganhamos na lotofácil?"}}}
        return process_whatsapp_webhook(payload, db_path=db_path)

    assert "bem-vindo(a)" in says("amigo-1")["message"]
    assert says("amigo-2")["reason"] == "pool_member"


def test_tables_are_created_once(db_path: Path) -> None:
    ensure_pool_tables(db_path)
    ensure_pool_tables(db_path)


def test_screen_has_the_page(client: TestClient) -> None:  # noqa: F811
    assert client.get("/pages/boloes.js").status_code == 200
