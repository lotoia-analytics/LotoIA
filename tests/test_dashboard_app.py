import pytest

from lotoia.backtesting import BacktestResult

from dashboard.app import (
    _backtest_games_dataframe,
    _distribution_chart,
    _format_numbers,
    _games_dataframe,
    _score_correlation_chart,
)
from dashboard.institutional_app import OFFICIAL_15_GROUPS_REGISTRY
from dashboard import institutional_app as ia


def test_format_numbers_uses_two_digits() -> None:
    assert _format_numbers([1, 2, 10, 25]) == "01 02 10 25"


def test_games_dataframe_contains_scores_and_rank() -> None:
    dataframe = _games_dataframe(
        [
            {
                "numbers": [1, 2, 3, 4, 5],
                "odd": 3,
                "even": 2,
                "sum": 15,
                "final_score": {"final_score": 87.5, "components": {}},
                "quadra_score": {"found_quadras": 12, "average_rank": 123.4},
            }
        ]
    )

    assert dataframe.loc[0, "rank"] == 1
    assert dataframe.loc[0, "final_score"] == 87.5
    assert dataframe.loc[0, "quadras"] == 12


def test_backtest_dataframe_and_charts_are_created() -> None:
    result = BacktestResult(
        contests_analyzed=1,
        games_per_contest=1,
        pool_size=1,
        history_window=20,
        total_games=1,
        average_hits=11,
        hit_distribution={"11": 1, "12": 0, "13": 0, "14": 0, "15": 0},
        best_game=None,
        worst_game=None,
        average_winner_final_score=70,
        final_score_hit_correlation=0,
        contest_results=[
            {
                "contest": 100,
                "target_numbers": list(range(1, 16)),
                "best_hits": 11,
                "average_hits": 11,
                "games": [
                    {
                        "contest": 100,
                        "numbers": list(range(1, 16)),
                        "hits": 11,
                        "final_score": {"final_score": 70, "components": {}},
                        "quadra_score": {"found_quadras": 20, "average_rank": 300},
                    }
                ],
            }
        ],
    )

    dataframe = _backtest_games_dataframe(result)
    distribution_chart = _distribution_chart(result.hit_distribution)
    correlation_chart = _score_correlation_chart(result)

    assert dataframe.loc[0, "concurso"] == 100
    assert dataframe.loc[0, "acertos"] == 11
    assert distribution_chart.data
    assert correlation_chart.data


def test_official_group_registry_has_expected_sizes() -> None:
    assert {group: len(games) for group, games in OFFICIAL_15_GROUPS_REGISTRY.items()} == {
        "G50": 50,
        "G30": 30,
        "G20": 20,
        "G10": 10,
    }


def test_clean_law15_generation_payload_is_isolated(
    monkeypatch: pytest.MonkeyPatch,
    sovereign_generation_enabled,
) -> None:
    monkeypatch.setattr(ia, "get_latest_official_contest", lambda: {"contest_number": 3700, "dezenas": list(range(1, 16))})
    monkeypatch.setattr(ia, "load_all_output_signatures", lambda: [])
    monkeypatch.setattr(
        ia,
        "_invoke_sovereign_adm_generate_best_games",
        lambda **kwargs: {
            "games": [
                {"numbers": list(range(1, 16))},
                {"numbers": list(range(2, 17))},
            ],
            "generation_path": "LEI15_CORE_002",
        },
    )
    monkeypatch.setattr(
        ia,
        "output_commander_validate_games",
        lambda games, **kwargs: {
            "status_comandante_saida": "APROVADO",
            "quantidade_jogos_rejeitados": 0,
            "quantidade_jogos_aprovados": len(games),
            "quantidade_jogos_unicos": len(games),
            "historical_deduplication_mode": "AUDIT_ONLY",
            "historical_duplicates_removed": 0,
        },
    )
    monkeypatch.setattr(ia.st, "session_state", {})

    result = ia._run_clean_law15_generation(requested_count=10)

    assert result["generation_mode"] == "LEI15_CORE_002_SOVEREIGN"
    assert result["policy_mode"] == "ADR_047_CONSTITUTIONAL"
    assert result["selected_quantity"] == 10
    assert result["dezenas_por_jogo"] == 15
    assert result["batch_fill_strategy"] == "SOVEREIGN_GENERATE_BEST_GAMES"
    assert result["sovereign_generation_path"] == "generate_best_games"
    assert result["legacy_generation_flow"] == "ARCHIVED"
    assert result["legacy_dashboard_generation"] == "BYPASSED"


@pytest.mark.parametrize("requested_count", [10, 20, 30, 50])
def test_clean_law15_generation_page_requests_operational_sizes(
    monkeypatch: pytest.MonkeyPatch,
    sovereign_generation_enabled,
    requested_count: int,
) -> None:
    monkeypatch.setattr(ia, "get_latest_official_contest", lambda: {"contest_number": 3700, "dezenas": list(range(1, 16))})
    monkeypatch.setattr(ia, "load_all_output_signatures", lambda: [])

    def fake_sovereign_generate(**kwargs):
        total_games = int(kwargs.get("requested_count", 0) or 0)
        return {
            "games": [{"numbers": list(range(1, 16))} for _ in range(total_games)],
            "generation_path": "LEI15_CORE_002",
        }

    monkeypatch.setattr(ia, "_invoke_sovereign_adm_generate_best_games", fake_sovereign_generate)
    monkeypatch.setattr(
        ia,
        "output_commander_validate_games",
        lambda games, **kwargs: {
            "status_comandante_saida": "APROVADO",
            "quantidade_jogos_rejeitados": 0,
            "quantidade_jogos_aprovados": len(games),
            "quantidade_jogos_unicos": len(games),
            "historical_deduplication_mode": "AUDIT_ONLY",
            "historical_duplicates_removed": 0,
        },
    )
    monkeypatch.setattr(ia.st, "session_state", {})

    result = ia._run_clean_law15_generation(requested_count=requested_count)

    assert len(result["games"]) == requested_count
    assert result["fill_diagnostics"]["fill_completed"] is True
    assert result["fill_diagnostics"]["insufficient_reason"] == "none"
