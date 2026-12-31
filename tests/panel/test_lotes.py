"""Gerar e conferir sem a tela em Streamlit."""

from __future__ import annotations

from pathlib import Path

import pytest

from lotoia.data.loader import load_draws_from_database
from lotoia.database.database import (
    GeneratedGame,
    GenerationEvent,
    InstitutionalOutputSignature,
    LotoiaClient,
    LotoiaClientGeneration,
    ReconciliationGame,
    ReconciliationRun,
    get_session,
)
from lotoia.operations.lot_cards import load_latest_checks, load_lot_cards
from lotoia.operations.lot_checking import LotCheckError, check_lot, check_ready_lots, checkable_lot_ids
from lotoia.operations.lot_creation import LotCreationError, create_lot, resolve_target
from lotoia.public.persistence import GenerationEventRepository
from tests.panel.conftest import LATEST


@pytest.mark.parametrize("size", [15, 17, 23])
def test_lot_is_saved_with_every_card(db_path: Path, size: int) -> None:
    lot = create_lot(quantity=4, card_size=size, seed=9, db_path=db_path)

    assert lot.target_contest == LATEST + 1
    assert all(len(set(card)) == size for card in lot.cards)
    [saved] = load_lot_cards(db_path)
    assert (saved.lot_id, saved.card_size, saved.cards) == (lot.lot_id, size, lot.cards)
    assert saved.spread
    with get_session(db_path) as session:
        assert session.query(InstitutionalOutputSignature).count() == 4
        assert {g.target_contest for g in session.query(GeneratedGame)} == {LATEST + 1}


def test_same_cards_are_not_saved_twice(db_path: Path) -> None:
    create_lot(quantity=3, card_size=15, seed=9, db_path=db_path)
    with pytest.raises(LotCreationError, match="já tinham sido gerados"):
        create_lot(quantity=3, card_size=15, seed=9, db_path=db_path)
    assert len(load_lot_cards(db_path)) == 1


def test_lot_skips_games_the_owner_got_on_whatsapp(db_path: Path) -> None:
    wanted = create_lot(quantity=3, card_size=15, seed=9, db_path=db_path)
    with get_session(db_path) as session:  # O mesmo jogo, como se só o WhatsApp o tivesse gravado.
        session.query(InstitutionalOutputSignature).delete()
        session.query(GeneratedGame).filter(GeneratedGame.game_index > 1).delete()
        session.query(GeneratedGame).update({"origin": "owner_whatsapp"})
        session.commit()
    lot = create_lot(quantity=3, card_size=15, seed=9, db_path=db_path)
    assert lot.cards == wanted.cards[1:] and lot.repeated_removed == 1


@pytest.mark.parametrize("order", [{"quantity": 0, "card_size": 15}, {"quantity": 101, "card_size": 15}, {"quantity": 5, "card_size": 24}])
def test_order_outside_the_limits_is_refused(db_path: Path, order: dict[str, int]) -> None:
    with pytest.raises(LotCreationError):
        create_lot(**order, db_path=db_path)


def test_target_limits(db_path: Path) -> None:
    assert resolve_target(None, db_path) == LATEST + 1
    assert resolve_target(1, db_path) == 1
    assert resolve_target(LATEST + 10, db_path) == LATEST + 10
    with pytest.raises(LotCreationError):
        resolve_target(LATEST + 11, db_path)


def test_generation_switch_is_respected(db_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOTOIA_LEI15_CORE_002_GENERATION_ENABLED", "0")
    with pytest.raises(LotCreationError, match="desligada"):
        create_lot(quantity=1, card_size=15, db_path=db_path)


def test_check_counts_every_number_once(db_path: Path) -> None:
    lot = create_lot(quantity=6, card_size=18, target_contest=LATEST, seed=5, db_path=db_path)
    assert checkable_lot_ids(db_path) == {lot.lot_id}

    assert check_lot(lot.lot_id, db_path) == LATEST

    drawn = set(load_draws_from_database(db_path)[-1].numbers)
    hits = [len(drawn & set(card)) for card in lot.cards]
    assert list(load_latest_checks(db_path)[lot.lot_id].hits) == hits
    assert checkable_lot_ids(db_path) == set()
    with get_session(db_path) as session:
        run = session.query(ReconciliationRun).one()
        assert (run.best_hits, run.total_hits) == (max(hits), sum(hits))
        assert run.prize_count == sum(hit >= 11 for hit in hits)
        assert session.query(ReconciliationGame).count() == 6
        summary = session.get(GenerationEvent, lot.lot_id).context_json["checked_result_summary"]
        assert summary["contest_number"] == LATEST

    with pytest.raises(LotCheckError, match="já foi conferido"):
        check_lot(lot.lot_id, db_path)


def test_lot_waits_for_its_own_draw(db_path: Path) -> None:
    lot = create_lot(quantity=2, card_size=15, seed=5, db_path=db_path)
    with pytest.raises(LotCheckError, match="ainda não tem resultado"):
        check_lot(lot.lot_id, db_path)
    assert checkable_lot_ids(db_path) == {lot.lot_id}
    with pytest.raises(LotCheckError, match="não existe"):
        check_lot(999, db_path)


def test_ready_lots_are_checked_only_against_their_contest(db_path: Path) -> None:
    ready = create_lot(quantity=2, card_size=15, target_contest=LATEST, seed=5, db_path=db_path)
    older = create_lot(quantity=2, card_size=15, target_contest=LATEST - 3, seed=6, db_path=db_path)
    waiting = create_lot(quantity=2, card_size=15, seed=7, db_path=db_path)

    assert check_ready_lots(db_path) == [ready.lot_id, older.lot_id]
    checks = load_latest_checks(db_path)
    assert {lot: check.contest for lot, check in checks.items()} == {ready.lot_id: LATEST, older.lot_id: LATEST - 3}
    assert checkable_lot_ids(db_path) == {waiting.lot_id}
    assert check_ready_lots(db_path) == []


def test_whatsapp_order_uses_the_contest_of_the_order(db_path: Path) -> None:
    # Como o bot grava: o concurso fica só no pedido do cliente.
    lot_id = GenerationEventRepository(db_path).insert(
        lead_id=1,
        generated_games=[{"numbers": list(range(1, 16))}],
        ml_enabled=False,
        seed=1,
        strategy="whatsapp_statistical_v1",
        ranking_score=0.0,
        execution_time_ms=0.0,
        origin="whatsapp_bot",
        context={"source": "whatsapp_bot"},
    )["id"]
    with get_session(db_path) as session:
        client = LotoiaClient(phone="5511900000000", name="Teste")
        session.add(client)
        session.flush()
        session.add(
            LotoiaClientGeneration(
                client_id=client.id,
                phone=client.phone,
                formato=15,
                quantidade=1,
                jogos=[],
                generation_event_id=lot_id,
                concurso_alvo=LATEST,
            )
        )
        session.commit()

    assert load_lot_cards(db_path)[0].target_contest == LATEST
    assert check_ready_lots(db_path) == [lot_id]
    assert load_latest_checks(db_path)[lot_id].contest == LATEST
