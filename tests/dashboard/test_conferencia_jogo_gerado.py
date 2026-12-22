"""A conferência usa as dezenas de cada jogo gerado, nunca um cartão fixo."""

from __future__ import annotations



from dashboard import institutional_app as admin_app

GAME_A = [1, 3, 4, 6, 7, 8, 11, 12, 13, 17, 19, 20, 21, 22, 25]
GAME_B = [2, 3, 5, 6, 9, 11, 12, 13, 14, 15, 19, 21, 22, 23, 24]
OFFICIAL = [1, 3, 4, 6, 7, 8, 11, 12, 13, 17, 19, 20, 2, 5, 9]


def test_15d_games_are_checked_with_their_own_numbers() -> None:
    for game in (GAME_A, GAME_B):
        for payload in (
            {"numbers": game},
            {"numbers": game, "final_card_numbers": game},
        ):
            info = admin_app._select_conference_numbers(
                {**payload, "formato_cartao": 15}
            )
            assert info["conference_numbers"] == game
