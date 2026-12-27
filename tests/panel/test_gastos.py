"""Gastos e prêmios: só o que foi marcado como apostado, mês a mês."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from lotoia.database.database import LotofacilOfficialHistory, PlacedBet, get_session
from lotoia.operations import turbo
from lotoia.operations.lot_checking import check_lot
from lotoia.operations.lot_creation import create_lot
from lotoia.operations.placed_bets import mark_bet
from lotoia.operations.turbo import Draw, save_draws
from tests.panel.conftest import LATEST
from tests.panel.test_painel import LOGIN, client  # noqa: F401
from tests.panel.test_turbo import HOUR, NOON, history  # noqa: F401

VALUES = {15: 1_000_000.0, 14: 1000.0, 13: 35.0, 12: 14.0, 11: 7.0}


def _publish(db_path: Path) -> None:
    rows = [{"faixa": 16 - hits, "valorPremio": value} for hits, value in VALUES.items()]
    with get_session(db_path) as session:
        session.get(LotofacilOfficialHistory, LATEST).metadata_json = json.dumps(
            {"listaRateioPremio": rows}
        )
        session.commit()


def test_only_marked_cards_enter_the_balance(client: TestClient, db_path: Path) -> None:  # noqa: F811
    done = create_lot(quantity=30, card_size=15, target_contest=LATEST, seed=1, db_path=db_path).lot_id
    waiting = create_lot(quantity=5, card_size=15, seed=2, db_path=db_path).lot_id
    check_lot(done, db_path)
    client.post("/api/login", json=LOGIN)
    assert client.get("/api/money").json()["months"] == []

    prized = client.get(f"/api/lots/{done}").json()["prized_cards"]
    winner = prized[0]
    loser = next(n for n in range(1, 31) if n not in {card["card"] for card in prized})
    for card in (winner["card"], loser):
        mark_bet(done, card, placed=True, db_path=db_path)
    mark_bet(waiting, 1, placed=True, db_path=db_path)

    # Sem o valor publicado, o prêmio fica à parte e não vira zero em silêncio.
    [month] = client.get("/api/money").json()["months"]
    assert (month["spent"], month["back"], month["waiting"], month["unknown"]) == (10.5, 0, 3.5, 1)

    _publish(db_path)
    data = client.get("/api/money").json()
    [month] = data["months"]
    value = VALUES[winner["hits"]]
    assert (month["back"], month["unknown"], month["prized"], month["cards"]) == (value, 0, 1, 3)
    assert month["balance"] == data["total"]["balance"] == value - 10.5
    assert {bet["lot"]: bet["waiting"] for bet in month["bets"]} == {done: 0, waiting: 3.5}


def test_months_follow_the_brazilian_clock(client: TestClient, db_path: Path) -> None:  # noqa: F811
    lot = create_lot(quantity=2, card_size=15, seed=2, db_path=db_path).lot_id
    # 1h UTC de 1º de janeiro ainda é 31 de dezembro em São Paulo.
    for card, at in ((1, datetime(2027, 1, 1, 1, tzinfo=UTC)), (2, datetime(2027, 1, 1, 4, tzinfo=UTC))):
        with get_session(db_path) as session:
            session.add(PlacedBet(generation_event_id=lot, card_number=card, cost=3.5, placed_at=at))
            session.commit()
    client.post("/api/login", json=LOGIN)
    data = client.get("/api/money").json()
    assert [(m["month"], m["spent"]) for m in data["months"]] == [("2027-01", 3.5), ("2026-12", 3.5)]
    assert data["total"]["spent"] == 7


@pytest.mark.usefixtures("history")
def test_turbo_has_its_own_account(client: TestClient, db_path: Path) -> None:  # noqa: F811
    lot_id = turbo.create_lot(quantity=3, card_size=18, draws=2, seed=1, now=NOON, db_path=db_path)
    client.post("/api/login", json=LOGIN)
    url = f"/api/turbo/lots/{lot_id}"
    assert client.get(url).json()["stake"] is None
    assert client.get("/api/turbo/money").json()["months"] == []
    for wrong in (0, 5):
        assert client.post(f"{url}/bet", json={"stake": wrong}).status_code == 422
    assert client.post("/api/turbo/lots/99/bet", json={"stake": 1}).status_code == 422

    client.post(f"{url}/bet", json={"stake": 1})
    saved = client.post(f"{url}/bet", json={"stake": 2}).json()
    assert (saved["stake"], saved["spent"]) == (2, 12)

    save_draws([Draw(121, NOON + HOUR, tuple(saved["all_cards"][0][:15]))], db_path)
    won = client.get(url).json()["prized"]
    [month] = client.get("/api/turbo/money").json()["months"]
    assert won >= 1 and month["back"] == won * 2 * 1100
    assert (month["spent"], month["waiting"], month["balance"]) == (12, 6, month["back"] - 12)
    assert client.get("/api/money").json()["months"] == []

    client.post(f"{url}/bet", json={"stake": None})
    assert client.get("/api/turbo/money").json()["months"] == []


def test_screen_has_the_page(client: TestClient) -> None:  # noqa: F811
    assert client.get("/pages/gastos.js").status_code == 200
