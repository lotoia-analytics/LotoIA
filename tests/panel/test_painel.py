"""Login, leituras e tela do painel novo."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from backend.panel import app as panel
from backend.panel import auth, queries
from lotoia.authentication import AuthenticationService
from lotoia.clients.draw_schedule import SAO_PAULO
from lotoia.database.contest_repository import ContestRepository
from lotoia.database.database import AuthSession, LotofacilOfficialHistory, get_session
from lotoia.operations.lot_checking import check_lot
from lotoia.operations.lot_creation import create_lot
from lotoia.operations.placed_bets import ensure_placed_bets_table, load_placed_bets
from tests.panel.conftest import LATEST

EMAIL, PASSWORD = "dono@exemplo.com", "Senha-de-teste-1"
LOGIN = {"email": EMAIL, "password": PASSWORD}


@pytest.fixture
def client(db_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setattr(auth, "DEFAULT_DATABASE_PATH", db_path)
    monkeypatch.setattr(auth, "guard", auth.LoginGuard())
    monkeypatch.setattr(queries, "DB", db_path)
    queries._history.cache_clear()
    queries._memory.cache_clear()
    AuthenticationService(db_path).register_user(email=EMAIL, password=PASSWORD, role="admin")
    yield TestClient(panel.app)
    queries._history.cache_clear()
    queries._memory.cache_clear()


def test_every_api_route_needs_login(client: TestClient) -> None:
    routes = [r for r in panel.app.routes if isinstance(r, APIRoute) and r.path.startswith("/api")]
    assert len(routes) > 15
    for route in routes:
        if route.path == "/api/login":
            continue
        path = route.path.format(lot_id=1, contest=1, size=15, pool_id=1, member_id=1) if "{" in route.path else route.path
        for method in route.methods:
            assert client.request(method, path, json={}).status_code == 401, path


def test_login_and_logout(client: TestClient) -> None:
    response = client.post("/api/login", json=LOGIN)
    assert response.json() == {"email": EMAIL}
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    token = client.cookies[auth.COOKIE]
    assert client.get("/api/me").status_code == 200

    client.post("/api/logout", json={})
    client.cookies.set(auth.COOKIE, token)
    assert client.get("/api/me").status_code == 401


def test_cookie_is_secure_in_production(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(auth, "is_cloud_production_runtime", lambda: True)
    assert "secure" in client.post("/api/login", json=LOGIN).headers["set-cookie"].lower()


def test_only_the_admin_enters(client: TestClient, db_path: Path) -> None:
    other = {"email": "outra@exemplo.com", "password": PASSWORD}
    AuthenticationService(db_path).register_user(**other, role="user")
    assert client.post("/api/login", json=other).status_code == 403
    assert client.get("/api/me").status_code == 401


def test_session_expires(client: TestClient, db_path: Path) -> None:
    client.post("/api/login", json=LOGIN)
    with get_session(db_path) as session:
        session.query(AuthSession).update(
            {AuthSession.created_at: datetime.now(UTC) - auth.SESSION_LIFE - timedelta(minutes=1)}
        )
        session.commit()
    assert client.get("/api/me").status_code == 401


def test_wrong_passwords_lock_only_who_typed_them(client: TestClient) -> None:
    wrong = {**LOGIN, "password": "errada"}
    stranger, owner = {"X-Real-IP": "10.0.0.1"}, {"X-Real-IP": "10.0.0.2"}
    for _ in range(auth.MAX_FAILURES_PER_CLIENT):
        assert client.post("/api/login", json=wrong, headers=stranger).status_code == 401
    assert client.post("/api/login", json=LOGIN, headers=stranger).status_code == 429
    assert client.post("/api/login", json=LOGIN, headers=owner).status_code == 200


@pytest.mark.parametrize("hour", ["19:59", "20:55", "23:30"])
def test_home_keeps_the_contest_until_its_result(
    db_path: Path, monkeypatch: pytest.MonkeyPatch, hour: str
) -> None:
    moment = datetime.fromisoformat(f"2026-12-23T{hour}").replace(tzinfo=SAO_PAULO)
    monkeypatch.setattr(queries, "DB", db_path)
    monkeypatch.setattr(queries, "datetime", SimpleNamespace(now=lambda _zone: moment))

    def shown() -> tuple[int, str, str]:
        draw = queries.next_draw()
        return draw["contest"], draw["draw_at"][:16], draw["bets_close_at"][:16]

    assert shown() == (LATEST + 1, "2026-12-23T21:00", "2026-12-23T20:00")
    if hour == "23:30":
        ContestRepository(db_path).save_official_history_contest(
            {"concurso": LATEST + 1, "data": "23/12/2026", "dezenas": [f"{n:02d}" for n in range(1, 16)]}
        )
        assert shown() == (LATEST + 2, "2026-12-24T17:00", "2026-12-24T16:00")


def test_pages_read_the_saved_lots(client: TestClient, db_path: Path) -> None:
    done = create_lot(quantity=12, card_size=18, target_contest=LATEST, seed=1, db_path=db_path)
    waiting = create_lot(quantity=2, card_size=15, seed=2, db_path=db_path)
    check_lot(done.lot_id, db_path)
    client.post("/api/login", json=LOGIN)

    home = client.get("/api/home").json()
    assert home["result"]["contest"] == LATEST
    assert [row["id"] for row in home["waiting"]] == [waiting.lot_id]
    assert home["latest_contest"]["contest"] == LATEST

    lot = client.get(f"/api/lots/{done.lot_id}").json()
    assert lot["prized"] == len(lot["prized_cards"]) == home["totals"]["prized"] > 0
    assert min(card["hits"] for card in lot["prized_cards"]) >= 11
    assert lot["value"] is None  # valor ainda não publicado: "a divulgar", nunca zero
    listed = {row["id"]: row for row in client.get("/api/lots").json()}
    assert (listed[done.lot_id]["situation"], listed[waiting.lot_id]["situation"]) == ("premiado", "a_conferir")
    assert not listed[waiting.lot_id]["ready"]
    assert listed[done.lot_id]["best"] == max(card["hits"] for card in lot["prized_cards"])
    assert listed[waiting.lot_id]["best"] is None

    assert client.get(f"/api/lots/{done.lot_id}/simulation").status_code == 404
    assert client.get(f"/api/coverage/lot/{done.lot_id}").json()["cards"] == 12
    assert client.get("/api/coverage/size/18").json()["lots"] == 1
    assert client.get("/api/coverage/size/22").status_code == 404


def test_queries(client: TestClient) -> None:
    client.post("/api/login", json=LOGIN)
    assert client.get("/api/contests/latest").json()["contest"] == LATEST
    assert client.get("/api/contests/999").status_code == 404
    assert len(client.get("/api/contests/recent?window=10").json()) == 10
    assert client.get("/api/numbers?window=0").json()["window"] == LATEST
    assert len(client.get("/api/moves?window=20").json()["draws"]) == 20
    for option in client.get("/api/patterns?key=soma").json()["options"]:
        assert client.get(f"/api/patterns?key={option['key']}").json()["rows"]
    assert client.get("/api/patterns?key=nada").status_code == 404
    card = client.post("/api/card", json={"numbers": list(range(1, 17))}).json()
    assert len(card["numbers"]) == 16
    assert client.post("/api/card", json={"numbers": [1, 2]}).status_code == 422


def test_board_lines_and_positions(client: TestClient) -> None:
    client.post("/api/login", json=LOGIN)
    latest = client.get("/api/contests/latest").json()
    before = client.get(f"/api/contests/{LATEST - 1}").json()
    assert latest["board"][0] == {"key": "repetidas", "label": "Repetidas", "numbers": before["numbers"]}
    # No cartão do próximo concurso, as repetidas são as do último.
    assert client.get("/api/board").json()[0]["numbers"] == latest["numbers"]
    assert [g["key"] for g in client.get("/api/contests/1").json()["board"]] == ["primos", "fibonacci", "moldura"]

    lines = client.get("/api/lines?window=0").json()
    assert lines["window"] == LATEST
    assert sum(row["last"] for row in lines["lines"]) == sum(row["last"] for row in lines["columns"]) == 15
    positions = client.get("/api/positions?window=50").json()["rows"]
    assert [row["last"] for row in positions] == latest["numbers"]
    assert sum(row["count"] for row in client.get("/api/moves").json()["lengths"]) > 0


def test_prices_use_the_last_contest_with_all_prizes(client: TestClient, db_path: Path) -> None:
    client.post("/api/login", json=LOGIN)
    empty = client.get("/api/prices").json()
    assert empty["contest"] is None
    assert set(empty["sizes"][0]["prizes"].values()) == {None}

    values = {1: 1_000_000.0, 2: 2000.0, 3: 35.0, 4: 14.0, 5: 7.0}
    with get_session(db_path) as session:
        # No último ninguém fez 15 acertos.
        for contest, tiers in ((LATEST, {**values, 1: 0}), (LATEST - 1, values)):
            session.get(LotofacilOfficialHistory, contest).metadata_json = json.dumps(
                {"listaRateioPremio": [{"faixa": k, "valorPremio": v} for k, v in tiers.items()]}
            )
        session.commit()
    prices = client.get("/api/prices").json()
    assert prices["contest"] == LATEST - 1
    rows = {row["size"]: row for row in prices["sizes"]}
    assert list(rows) == [15, 16, 17, 18, 19, 20]
    assert (rows[15]["price"], rows[16]["price"], rows[20]["price"]) == (3.5, 56.0, 54264.0)
    assert rows[15]["prizes"]["11"] == 7.0
    # 16 dezenas com 15 acertos: um prêmio de 15 e quinze de 14.
    assert rows[16]["prizes"]["15"] == 1_030_000.0
    assert rows[15]["one_in"] == 3268760


def test_screen_is_served_with_its_files(client: TestClient) -> None:
    page = client.get("/")
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    for path in ("app.js", "core.js", "ui.js", "app.css", "vendor/htm-preact.js", "pages/consultas.js", "pages/apostar.js", "img/favicon.png"):
        assert client.get(f"/{path}").status_code == 200, path
    health = client.get("/health").json()
    assert health["status"] == "ok"
    # Até a resposta sem login traz a versão: é por ela que a aba antiga se atualiza.
    assert client.get("/api/me").headers["x-panel-version"] == health["git_sha"]
    assert client.get("/app.py").status_code == 404


def test_bets_are_noted_card_by_card(client: TestClient, db_path: Path) -> None:
    lot = create_lot(quantity=3, card_size=16, seed=2, db_path=db_path)
    client.post("/api/login", json=LOGIN)
    url = f"/api/lots/{lot.lot_id}"
    before = client.get(url).json()
    assert (before["can_bet"], before["card_cost"], before["bet_cards"]) == (True, 56.0, [])

    for card in (3, 1, 1):
        saved = client.post(f"{url}/bets", json={"card": card, "placed": True})
        assert saved.status_code == 200
    assert saved.json() == {"bet_cards": [1, 3], "bets": 2, "spent": 112.0}
    [listed] = client.get("/api/lots").json()
    assert (listed["bets"], listed["spent"]) == (2, 112.0)
    assert client.get("/api/home").json()["waiting"][0]["bets"] == 2

    client.post(f"{url}/bets", json={"card": 3, "placed": False})
    assert client.get(url).json()["bet_cards"] == [1]
    for wrong in (0, 4):
        assert client.post(f"{url}/bets", json={"card": wrong, "placed": True}).status_code == 422
    assert client.post("/api/lots/999/bets", json={"card": 1, "placed": True}).status_code == 422


def test_what_cannot_be_bet(client: TestClient, db_path: Path) -> None:
    drawn = create_lot(quantity=1, card_size=15, target_contest=LATEST, seed=1, db_path=db_path)
    large = create_lot(quantity=1, card_size=21, seed=2, db_path=db_path)
    client.post("/api/login", json=LOGIN)
    for lot in (drawn, large):
        assert not client.get(f"/api/lots/{lot.lot_id}").json()["can_bet"]
    refused = client.post(f"/api/lots/{large.lot_id}/bets", json={"card": 1, "placed": True})
    assert refused.status_code == 422 and "até 20" in refused.json()["detail"]


def test_bets_table_is_created_once(db_path: Path) -> None:
    ensure_placed_bets_table(db_path)
    ensure_placed_bets_table(db_path)
    assert load_placed_bets(db_path) == {}


def test_generation_shows_the_price_of_each_size(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(panel, "resolve_target", lambda _: LATEST + 1)
    client.post("/api/login", json=LOGIN)
    prices = {row["size"]: row["price"] for row in client.get("/api/generation").json()["sizes"]}
    assert prices == {
        15: 3.5, 16: 56, 17: 476, 18: 2856, 19: 13566, 20: 54264, 21: None, 22: None, 23: None,
    }  # fmt: skip
