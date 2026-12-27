"""LotoTurbo: sorteios lidos pela extensão, lotes próprios e nada misturado com a Caixa."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from lotoia.operations import turbo
from lotoia.operations.lot_cards import load_lot_cards
from lotoia.operations.lot_checking import check_ready_lots
from lotoia.operations.turbo import Draw, TurboError, next_slots, save_draws
from lotoia.statistics.official_pattern_memory import to_matrix
from tests.panel.test_painel import LOGIN, client  # noqa: F401

NOON = datetime(2026, 12, 25, 12, tzinfo=UTC)
NUMBERS = tuple(range(1, 16))
HOUR = timedelta(hours=1)
PAST = 120


@pytest.fixture
def history(db_path: Path) -> list[Draw]:
    """Sorteios 1 a 120, o último ao meio-dia."""
    rng = np.random.default_rng(5)
    draws = [
        Draw(n, NOON - (PAST - n) * HOUR, tuple(sorted(int(x) + 1 for x in rng.permutation(25)[:15])))
        for n in range(1, PAST + 1)
    ]
    save_draws(draws, db_path)
    return draws


def test_next_slot_is_open_until_its_time(db_path: Path) -> None:
    def first(minute: int) -> datetime:
        return next_slots(3, now=NOON + timedelta(minutes=minute), db_path=db_path)[0].at

    assert (first(0), first(59), first(60)) == (NOON + HOUR, NOON + HOUR, NOON + 2 * HOUR)


def test_published_draws_come_before_the_estimate(db_path: Path) -> None:
    # O site pulou as 13h: o painel não inventa esse horário.
    save_draws([Draw(8, NOON + 2 * HOUR), Draw(9, NOON + 3 * HOUR)], db_path)
    slots = next_slots(4, now=NOON, db_path=db_path)
    assert [(slot.at - NOON) // HOUR for slot in slots] == [2, 3, 4, 5]
    assert [slot.number for slot in slots] == [8, 9, None, None]


def test_a_saved_result_does_not_change(db_path: Path) -> None:
    assert save_draws([Draw(7, NOON)], db_path) == 0
    assert save_draws([Draw(7, NOON, NUMBERS)], db_path) == 1
    assert save_draws([Draw(7, NOON, tuple(range(2, 17))), Draw(7, NOON)], db_path) == 0
    assert turbo.load_results(db_path) == [Draw(7, NOON, NUMBERS)]


@pytest.mark.parametrize("numbers", [(1, 2), (1,) * 15, tuple(range(12, 27))])
def test_wrong_draws_are_refused(db_path: Path, numbers: tuple[int, ...]) -> None:
    with pytest.raises(TurboError):
        save_draws([Draw(7, NOON, numbers)], db_path)


@pytest.mark.parametrize("order", [{"card_size": 15}, {"quantity": 0}, {"draws": 25}, {"first": NOON}])
def test_orders_outside_the_rules_are_refused(db_path: Path, order: dict[str, object]) -> None:
    with pytest.raises(TurboError):
        turbo.create_lot(**{"quantity": 1, "card_size": 17, "now": NOON, "db_path": db_path, **order})


def test_cards_follow_the_patterns_of_the_turbo(
    db_path: Path, history: list[Draw], monkeypatch: pytest.MonkeyPatch
) -> None:
    memories = []
    generate = turbo.generate_spread_batch
    monkeypatch.setattr(
        turbo, "generate_spread_batch", lambda memory, **kw: memories.append(memory) or generate(memory, **kw)
    )
    save_draws([Draw(PAST + 1, NOON + HOUR)], db_path)  # Ainda sem resultado: fica de fora.
    lot_id = turbo.create_lot(quantity=5, card_size=17, seed=1, now=NOON, db_path=db_path)
    [memory] = memories
    assert (memory.first_contest, memory.last_contest, memory.draws_count) == (1, PAST, PAST)
    assert memory.last_numbers == history[-1].numbers
    [lot] = turbo.load_lots(db_path, lot_id=lot_id)
    assert memory.fits(to_matrix(lot.cards), 17).all()


def test_without_enough_turbo_results_nothing_is_generated(db_path: Path) -> None:
    # A Caixa tem histórico de sobra no banco, mas ele não serve para a Turbo.
    save_draws([Draw(1, NOON, NUMBERS)], db_path)
    with pytest.raises(TurboError, match="há 1 e são precisos 100"):
        turbo.create_lot(quantity=1, card_size=17, now=NOON, db_path=db_path)


def test_results_can_be_read_in_part(db_path: Path, history: list[Draw]) -> None:
    assert turbo.load_results(db_path, limit=2) == [history[-1], history[-2]]
    assert turbo.load_results(db_path, since=NOON - HOUR) == [history[-1], history[-2]]


@pytest.mark.usefixtures("history")
def test_lot_is_checked_draw_by_draw_away_from_caixa(client: TestClient, db_path: Path) -> None:  # noqa: F811
    lot_id = turbo.create_lot(quantity=3, card_size=18, draws=3, seed=1, now=NOON, db_path=db_path)
    client.post("/api/login", json=LOGIN)
    url = f"/api/turbo/lots/{lot_id}"
    lot = client.get(url).json()
    assert (lot["done"], lot["draws"], lot["best"], lot["last_check"]) == (0, 3, None, None)
    assert client.get("/api/turbo").json()["checked"] == []

    # O primeiro sorteio é o do primeiro cartão: 15 acertos. O segundo repete com 14.
    card = lot["all_cards"][0]
    outside = next(n for n in range(1, 26) if n not in card)
    reading = {
        "draws": [
            {"number": 121, "scheduled_at": "2026-12-25T13:00:00.000Z", "numbers": card[:15]},
            {"number": 122, "scheduled_at": "2026-12-25T14:00:00.000Z", "numbers": [*card[:14], outside]},
        ]
    }
    assert client.post("/api/turbo/draws", json=reading).json() == {"new": 2}
    assert client.post("/api/turbo/draws", json=reading).json() == {"new": 0}
    lot = client.get(url).json()
    assert (lot["last_check"]["number"], lot["last_check"]["best"]) == (122, max(lot["checks"][1]["hits"]))
    assert datetime.fromisoformat(lot["pending"]) == NOON + 3 * HOUR
    assert [check["hits"][0] for check in lot["checks"][:2]] == [15, 14]
    assert (lot["done"], lot["best"]) == (2, 15)
    assert lot["prized"] == sum(hit == 15 for check in lot["checks"] for hit in check["hits"])
    assert lot["prize_per_real"] == 1100 * lot["prized"]

    home = client.get("/api/turbo").json()
    assert home["latest"]["number"] == 122 and [row["id"] for row in home["waiting"]] == [lot_id]
    assert [row["id"] for row in home["checked"]] == [lot_id]
    assert client.get("/api/turbo/draws?window=20").json()["stored"] == 122
    assert client.get("/api/turbo/lots/99").status_code == 404

    # Nada disso aparece do lado da Caixa.
    assert client.get("/api/lots").json() == [] and load_lot_cards(db_path) == []
    assert check_ready_lots(db_path) == []


@pytest.mark.usefixtures("history")
def test_screen_orders_the_next_draw(client: TestClient) -> None:  # noqa: F811
    client.post("/api/login", json=LOGIN)
    slot = client.get("/api/turbo").json()["slots"][1]
    made = client.post("/api/turbo/lots", json={"quantity": 2, "size": 17, "draws": 2, "first": slot["at"]})
    assert made.status_code == 200 and made.json()["first"] == slot["at"]
    assert client.get("/api/home").json()["turbo"][0]["at"] < slot["at"]
    for path in ("pages/turbo.js", "pages/loterias.js"):
        assert client.get(f"/{path}").status_code == 200


def test_tables_are_created_once(db_path: Path) -> None:
    turbo.ensure_turbo_tables(db_path)
    turbo.ensure_turbo_tables(db_path)
