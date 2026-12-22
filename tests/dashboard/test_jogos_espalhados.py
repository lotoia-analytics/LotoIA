import pytest

from dashboard import institutional_app, institutional_official_patterns
from dashboard.institutional_official_patterns import (
    ENV_SPREAD_GENERATION,
    build_spread_generation_payload,
    is_spread_generation_enabled,
)
from lotoia.data.loader import load_draws_csv


@pytest.fixture(autouse=True)
def _official_history(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(institutional_official_patterns, "load_draws", load_draws_csv)
    monkeypatch.delenv(ENV_SPREAD_GENERATION, raising=False)


@pytest.mark.parametrize("card_format", [15, 17, 20, 23])
def test_card_keeps_the_generated_numbers(card_format: int) -> None:
    payload = build_spread_generation_payload(
        requested_count=12, card_format=card_format, seed=4
    )
    games = payload["games"]
    expanded = institutional_app._expand_generation_games_for_format(games, card_format)
    assert [g["final_card_numbers"] for g in expanded] == [
        g["final_card_numbers"] for g in games
    ]
    for game in expanded:
        assert len(game["final_card_numbers"]) == card_format
        assert len(game["core_numbers"]) == 15
        assert set(game["core_numbers"]) <= set(game["final_card_numbers"])


def test_memory_stops_before_the_target_contest() -> None:
    payload = build_spread_generation_payload(
        requested_count=5, card_format=15, seed=4, target_contest=2000
    )
    memory = payload["spread_generation"]["pattern_memory"]
    assert memory["last_contest"] == 1999


@pytest.mark.parametrize(
    ("value", "enabled"), [("0", False), ("off", False), ("1", True)]
)
def test_can_be_turned_off(
    monkeypatch: pytest.MonkeyPatch, value: str, enabled: bool
) -> None:
    assert is_spread_generation_enabled()
    monkeypatch.setenv(ENV_SPREAD_GENERATION, value)
    assert is_spread_generation_enabled() is enabled
