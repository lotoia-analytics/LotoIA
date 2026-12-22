from scripts.ops.refazer_conferencias import check_game, checked_summary, game_context

OFFICIAL = [1, 2, 4, 5, 6, 7, 9, 10, 11, 14, 15, 17, 18, 20, 25]


def test_check_game_uses_the_generated_numbers() -> None:
    winner = check_game([25, *OFFICIAL[:10], 3, 8, 12, 13], OFFICIAL)
    assert winner["numbers"] == sorted(winner["numbers"])
    assert winner["hits"] == 11
    assert (winner["prize_status"], winner["prize_tier"]) == ("premiado", "faixa_11")
    loser = check_game([3, 8, 12, 13, 16, *OFFICIAL[:10]], OFFICIAL)
    assert (loser["hits"], loser["prize_status"], loser["prize_tier"]) == (
        10,
        "nao_premiado",
        "",
    )


def test_summary_and_context_match_the_panel_format() -> None:
    summary = checked_summary(3717, [9, 11, 12, 9])
    assert summary["games_count"] == 4
    assert summary["total_hits"] == 41
    assert summary["prize_count"] == summary["count_11_plus"] == 2
    assert summary["hit_distribution"] == {"12": 1, "11": 1, "9": 2}
    context = game_context("institutional", 2, 70.5, [1, 2, 3], [1, 2, 4])
    assert context["missing_draw_numbers"] == [4]
    assert context["extra_numbers"] == [3]
