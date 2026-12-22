from __future__ import annotations


import pytest

from dashboard import institutional_app as admin_app
from lotoia.governance.structural_rfe import RFEValidationResult


def _approve_rfe(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        admin_app,
        "validate_rfe_final_card",
        lambda numbers, previous: RFEValidationResult(
            approved=True,
            blocked_reasons=[],
            repeated_from_previous=0,
            empty_rows=[],
            empty_columns=[],
        ),
    )


def _direct_generation_candidates(quantity: int) -> list[dict[str, list[int]]]:
    return [
        {"numbers": list(range(1, 26))},
        {"numbers": list(range(2, 26)) + [1]},
        {"numbers": list(range(3, 26)) + [1, 2]},
    ] * max(4, quantity)


def test_generation_quantity_allowed_set() -> None:
    assert admin_app.ALLOWED_GENERATION_QUANTITIES == (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 20, 30, 50)


def test_generation_quantity_invalid_rejected() -> None:
    with pytest.raises(ValueError, match="Quantidade de jogos inválida"):
        admin_app._validate_generation_quantity(11)
    with pytest.raises(ValueError, match="Quantidade de jogos inválida"):
        admin_app._validate_generation_quantity(100)


@pytest.mark.parametrize("quantity", [10, 20, 30, 50])
def test_existing_quantities_10_20_30_50_still_pass(quantity: int) -> None:
    assert admin_app._validate_generation_quantity(quantity) == quantity
    assert quantity in admin_app.ALLOWED_GENERATION_QUANTITIES


def test_conference_respects_generated_quantity() -> None:
    games = [
        {
            "game_index": index,
            "numbers": list(range(1, 16)),
            "cartao_final": list(range(1, 16)),
            "final_card_numbers": list(range(1, 16)),
            "formato_cartao": 15,
        }
        for index in range(1, 6)
    ]
    rows = admin_app._compare_games_against_contest_for_export(games, list(range(1, 16)))
    assert len(rows) == 5
    assert all(row["origem_dezenas_conferencia"] == "cartao_final" for row in rows)


def test_export_respects_generated_quantity() -> None:
    games = [{"numbers": list(range(1, 16)), "formato_cartao": 15} for _ in range(7)]
    export_rows = admin_app._build_generation_export_rows(games)
    assert len(export_rows) == 7
    assert export_rows[0]["jogo"] == 1
    assert export_rows[-1]["jogo"] == 7
