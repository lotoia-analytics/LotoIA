"""M-OPS-078 — promoção parcial por jogo em lotes GP."""

from __future__ import annotations

import inspect
import random
from typing import Any

import pytest

import dashboard.institutional_app as institutional_app
from dashboard.institutional_build import BUILD_MARKER
from lotoia.ml.ml_operational_verdict import VERDICT_APROVADO, VERDICT_REPROVADO
from lotoia.operations.lot_operational_status import (
    STATUS_APPROVED_FOR_OFFICIALIZATION,
    STATUS_REJECTED,
)


def _diverse_card(index: int) -> list[int]:
    """Cartão 15D único por índice (15 dezenas distintas)."""
    numbers: list[int] = []
    cursor = index
    while len(numbers) < 15:
        candidate = (cursor % 25) + 1
        if candidate not in numbers:
            numbers.append(candidate)
        cursor += 7
    return sorted(numbers)


def _attention_card(reference: list[int], variant: int) -> list[int]:
    """Sobreposição elevada (13 dezenas) com assinatura distinta por variant."""
    shared = sorted(reference)[:13]
    pool = [number for number in range(1, 26) if number not in shared]
    first = pool[(variant - 1) * 2 % len(pool)]
    second = pool[((variant - 1) * 2 + 1) % len(pool)]
    return sorted(shared + [first, second])


def _build_phantom_card(acceptable_cards: list[list[int]], *, seed: int = 99) -> list[int]:
    rng = random.Random(seed)
    for _ in range(100_000):
        candidate = sorted(rng.sample(range(1, 26), 15))
        if all(len(set(candidate) & set(existing)) <= 12 for existing in acceptable_cards):
            return candidate
    raise RuntimeError("unable to build phantom card for attention/duplicate scenario")


def _policy_compliant_previous() -> list[int]:
    return sorted([2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24, 1, 3, 5])


def _build_low_overlap_cards(count: int, *, seed: int = 42) -> list[list[int]]:
    rng = random.Random(seed)
    cards: list[list[int]] = []
    attempts = 0
    while len(cards) < count and attempts < 100_000:
        attempts += 1
        candidate = sorted(rng.sample(range(1, 26), 15))
        if all(len(set(candidate) & set(existing)) <= 12 for existing in cards):
            cards.append(candidate)
    if len(cards) < count:
        raise RuntimeError(f"unable to build {count} low-overlap cards")
    return cards


def _build_thirty_game_lot() -> list[dict[str, Any]]:
    games: list[dict[str, Any]] = []
    acceptable_cards = _build_low_overlap_cards(22)
    phantom = _build_phantom_card(acceptable_cards)
    for index, numbers in enumerate(acceptable_cards, start=1):
        games.append({"game_index": index, "numbers": numbers})
    for offset, index in enumerate(range(23, 28), start=1):
        games.append({"game_index": index, "numbers": _attention_card(phantom, offset)})
    duplicate_numbers = list(phantom)
    for index in range(28, 31):
        games.append({"game_index": index, "numbers": duplicate_numbers})
    return games


def _lot_context_with_policy(**overrides: Any) -> dict[str, Any]:
    return _rejected_lot_context(
        previous_contest_numbers=_policy_compliant_previous(),
        **overrides,
    )


def _rejected_lot_context(**overrides: Any) -> dict[str, Any]:
    base = {
        "generation_event_id": 78,
        "ml_verdict": VERDICT_REPROVADO,
        "lot_operational_status": STATUS_REJECTED,
        "official_release_allowed": False,
        "partial_promotion_enabled": True,
    }
    base.update(overrides)
    return base


def _approved_lot_context(**overrides: Any) -> dict[str, Any]:
    base = {
        "generation_event_id": 79,
        "ml_verdict": VERDICT_APROVADO,
        "lot_operational_status": STATUS_APPROVED_FOR_OFFICIALIZATION,
        "official_release_allowed": True,
        "partial_promotion_enabled": True,
    }
    base.update(overrides)
    return base


def test_build_marker_v83() -> None:
    assert BUILD_MARKER == "institutional-adm-runtime-v84"


def _mock_policy_audit(games: list[dict[str, Any]], **_: Any) -> dict[str, Any]:
    per_game: list[dict[str, Any]] = []
    for index, game in enumerate(games):
        game_index = int(game.get("game_index", index + 1) or index + 1)
        if game_index <= 22:
            validation = {"approved": True, "violations": []}
        elif game_index <= 27:
            validation = {"approved": False, "violations": ["overlap_atencao"]}
        else:
            validation = {"approved": False, "violations": ["crit_duplicate"]}
        per_game.append({"game_index": game_index, "validation": validation})
    return {"per_game": per_game}


@pytest.fixture
def mock_policy_audit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "lotoia.operations.partial_game_promotion.analyze_batch_structural_policy_15d",
        _mock_policy_audit,
    )


def test_persist_snapshot_copies_game_quality_fields() -> None:
    source = inspect.getsource(institutional_app._persist_generation_snapshot)
    assert "game_quality_status" in source
    assert "game_conference_eligible" in source
    assert "partial_promotion_mission_id" in source


def test_analytical_loader_uses_filter_not_whole_lot_gate() -> None:
    source = inspect.getsource(institutional_app._load_accumulated_analytical_rows_light)
    assert "filter_analytical_games" in source
    assert "is_analytical_history_eligible" not in source
