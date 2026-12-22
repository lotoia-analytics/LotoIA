from __future__ import annotations

import streamlit as st

from lotoia.database.database import (
    create_database,
)
from dashboard.institutional_app import _institutional_source_map
from dashboard.institutional_app import _get_latest_contest
from dashboard.institutional_app import _load_csv_latest_contest_summary
from dashboard.institutional_app import _load_latest_contest_summary
from dashboard.institutional_app import _load_official_sync_contest_summary
from dashboard.institutional_app import _run_institutional_conference
def _contest(contest_number: int, numbers: list[int]) -> dict[str, object]:
    return {
        "contest_number": contest_number,
        "numbers": numbers,
        "draw_date": f"2026-05-{contest_number:02d}",
    }


def _game_numbers(hit_count: int) -> list[int]:
    if hit_count == 10:
        return list(range(1, 11)) + list(range(16, 21))
    if hit_count == 9:
        return list(range(1, 10)) + list(range(16, 22))
    return list(range(1, 9)) + list(range(16, 23))


def _build_generation(generation_event_id: int, ten_hit_games: int) -> dict[str, object]:
    games: list[dict[str, object]] = []
    results: list[dict[str, object]] = []
    for index in range(10):
        hit_count = 10 if index < ten_hit_games else 9
        numbers = _game_numbers(hit_count)
        game_signature = f"sig-{generation_event_id}-{index + 1}"
        games.append(
            {
                "game_index": index + 1,
                "numbers": numbers,
                "profile_type": "balanced",
                "perfil": "balanced",
                "game_signature": game_signature,
                "score": 0.75 if hit_count == 10 else 0.50,
            }
        )
        results.append(
            {
                "game_index": index + 1,
                "numbers": numbers,
                "hits": hit_count,
                "matched_numbers": list(range(1, hit_count + 1)),
                "missing_draw_numbers": list(range(hit_count + 1, 16)),
                "extra_numbers": list(range(16, 21)) if hit_count == 10 else list(range(16, 22)),
                "score_original": 0.75 if hit_count == 10 else 0.50,
                "profile_type": "balanced",
                "perfil": "balanced",
                "game_signature": game_signature,
            }
        )

    return {
        "generation_event_id": generation_event_id,
        "batch_id": "batch-351-360",
        "contest_number": 3699,
        "created_at": f"2026-06-01T12:{generation_event_id % 60:02d}:00+00:00",
        "total_games": 10,
        "games": games,
        "results": results,
    }


def test_batch_conference_materializes_global_memory(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "lotoia.db"
    create_database(db_path)
    monkeypatch.setattr("dashboard.institutional_app.DB_PATH", db_path, raising=False)

    contests = [{"contest_number": 3699, "numbers": list(range(1, 16)), "data": "2026-06-01"}]

    def fake_discovery(*args, **kwargs):
        base_policy = {
            "repeat_min": 7,
            "repeat_max": 10,
            "preferred_parity_pairs": [[7, 8], [8, 7]],
            "allowed_parity_pairs": [[7, 8], [8, 7]],
            "sequence_max": 6,
            "coverage_min": 0.4,
            "entropy_min": 0.45,
            "max_frequency_ratio": 0.7,
            "min_frequency_ratio": 0.2,
        }
        return {
            "policy": dict(base_policy),
            "policy_before": dict(base_policy),
            "policy_after": dict(base_policy),
            "policy_origin": "scientific_batch_reconciliation_memory",
            "based_on_memory_kind": "scientific_batch_reconciliation",
            "based_on_memory_id": 42,
            "based_on_batch_id": "batch-351-360",
            "based_on_generation_range": {
                "first_generation_event_id": 351,
                "last_generation_event_id": 360,
                "total_generations": 10,
                "total_games_checked": 100,
            },
            "based_on_best_generations": [351, 354],
        }

    monkeypatch.setattr("dashboard.institutional_app.discover_scientific_generation_policy", fake_discovery)
    monkeypatch.setattr("dashboard.institutional_app._load_imported_contest", lambda contest_number: contests[0])

    def _group(generation_event_id: int, ten_hit_games: int) -> dict[str, object]:
        games = []
        for index in range(10):
            hit_count = 10 if index < ten_hit_games else 9
            numbers = list(range(1, hit_count + 1)) + list(range(16, 16 + (15 - hit_count)))
            games.append(
                {
                    "game_index": index + 1,
                    "numbers": numbers[:15],
                    "profile_type": "balanced",
                    "score": 0.95 if hit_count == 10 else 0.55,
                }
            )
        return {
            "generation_event_id": generation_event_id,
            "batch_id": "batch-351-360",
            "created_at": f"2026-06-01T12:{generation_event_id % 60:02d}:00+00:00",
            "seed": 123 + generation_event_id,
            "strategy": "institutional_clean_hb",
            "total_games": 10,
            "target_contest": 3699,
            "is_conferida": False,
            "games": games,
            "structural_summary": {"games": 10},
        }

    monkeypatch.setattr(
        "dashboard.institutional_app._load_persisted_generation_event_groups",
        lambda batch_id=None: [
            _group(351, 7),
            _group(352, 1),
            _group(353, 1),
            _group(354, 7),
            _group(355, 1),
            _group(356, 1),
            _group(357, 1),
            _group(358, 1),
            _group(359, 1),
            _group(360, 1),
        ],
    )

    st.session_state.clear()
    st.session_state["institutional_active_batch_id"] = "batch-351-360"

    _run_institutional_conference(contest_number=3699)

    batch_result = dict(st.session_state.get("institutional_batch_conference_result") or {})
    check_result = dict(st.session_state.get("institutional_check_result") or {})

    assert batch_result["batch_id"] == "batch-351-360"
    assert batch_result["total_generations"] == 10
    assert batch_result["total_games_checked"] == 100
    assert batch_result["best_hits"] == 10
    assert batch_result["best_generations"][:2] == [351, 354]
    assert batch_result["classification"] == "STRONG_NEAR_MISS_BATCH"
    assert batch_result["count_10_exact"] == 22
    assert batch_result["count_11_exact"] == 0
    assert batch_result["count_12_exact"] == 0
    assert batch_result["count_13_exact"] == 0
    assert batch_result["count_14_exact"] == 0
    assert batch_result["count_15_exact"] == 0
    assert batch_result["count_11_plus"] == batch_result["count_11_exact"] + batch_result["count_12_exact"] + batch_result["count_13_exact"] + batch_result["count_14_exact"] + batch_result["count_15_exact"]
    assert batch_result["count_12_plus"] == batch_result["count_12_exact"] + batch_result["count_13_exact"] + batch_result["count_14_exact"] + batch_result["count_15_exact"]
    assert batch_result["hit_histogram"]["10"] == 22
    assert batch_result["batch_reconciliation_memory"]["memory_kind"] == "scientific_batch_reconciliation"
    assert batch_result["batch_reconciliation_memory"]["generation_range"]["total_games_checked"] == 100
    assert batch_result["batch_reconciliation_memory"]["generation_range"]["best_generations"][:2] == [351, 354]
    assert batch_result["games_with_11_plus"] == []
    assert len(batch_result["generation_results"]) == 10
    assert check_result["batch_conference_result"]["batch_id"] == "batch-351-360"
    assert check_result["batch_reconciliation_memory"]["memory_kind"] == "scientific_batch_reconciliation"


def test_latest_contest_sources_are_distinguished(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "lotoia.db"
    create_database(db_path)
    monkeypatch.setattr("dashboard.institutional_app.DB_PATH", db_path, raising=False)
    monkeypatch.setattr(
        "dashboard.institutional_app._load_official_sync_diagnostics",
        lambda: {
            "sync_status": "ok",
            "sync_timestamp": "2026-06-02T17:04:00+00:00",
            "imported_contest": 3700,
            "imported_numbers": [1, 3, 7, 8, 9, 10, 12, 13, 14, 17, 18, 19, 20, 23, 25],
            "payload": {
                "latest_contest": 3700,
                "latest_contest_record": {
                    "contest_number": 3700,
                    "data": "01/06/2026",
                    "dezenas": [1, 3, 7, 8, 9, 10, 12, 13, 14, 17, 18, 19, 20, 23, 25],
                },
            },
        },
    )

    csv_summary = _load_csv_latest_contest_summary()
    sync_summary = _load_official_sync_contest_summary()
    latest_summary = _load_latest_contest_summary()
    latest_contest = _get_latest_contest()

    assert csv_summary is not None
    assert csv_summary["contest_number"] == 3702
    assert sync_summary is not None
    assert sync_summary["contest_number"] == 3700
    assert sync_summary["source"] == "api_caixa_sincronizada"
    assert latest_summary is not None
    assert latest_summary["contest_number"] == 3700
    assert latest_summary["source"] == "api_caixa_sincronizada"
    assert latest_contest is not None
    assert latest_contest["contest_number"] == 3700


def test_institutional_source_map_separates_csv_api_and_persisted_history(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "lotoia.db"
    create_database(db_path)
    monkeypatch.setattr("dashboard.institutional_app.DB_PATH", db_path, raising=False)
    monkeypatch.setattr(
        "dashboard.institutional_app._load_official_history_diagnostics",
        lambda: {
            "total_lotofacil_official_history": 4,
            "contest_number_min": 3697,
            "contest_number_max": 3700,
            "total_concursos_faltantes": 0,
            "ultimo_concurso_lotofacil_official_history": 3700,
            "status_base_oficial": "OK",
        },
    )
    monkeypatch.setattr(
        "dashboard.institutional_app._load_official_sync_diagnostics",
        lambda: {
            "sync_status": "ok",
            "sync_timestamp": "2026-06-02T17:04:00+00:00",
            "imported_contest": 3700,
            "imported_numbers": [1, 3, 7, 8, 9, 10, 12, 13, 14, 17, 18, 19, 20, 23, 25],
            "payload": {
                "latest_contest": 3700,
                "latest_contest_record": {
                    "contest_number": 3700,
                    "data": "01/06/2026",
                    "dezenas": [1, 3, 7, 8, 9, 10, 12, 13, 14, 17, 18, 19, 20, 23, 25],
                },
            },
        },
    )
    monkeypatch.setattr(
        "dashboard.institutional_app._load_hai_latest_contest_summary",
        lambda: {"contest_number": 3700, "source": "lotofacil_official_history"},
    )
    snapshot = {"counts": {"imported_contests": 4}}

    source_map = _institutional_source_map(snapshot)
    source_by_layer = {row["camada"]: row for row in source_map}

    assert "export/auditoria/migração" in source_by_layer["CSV histórico versionado"]["uso"]
    assert source_by_layer["API oficial"]["uso"].endswith("3700")
    assert "último concurso persistido=3700" in source_by_layer["Banco persistido"]["uso"]
    assert "lotofacil_official_history=4" in source_by_layer["Banco persistido"]["uso"]
    assert "primeiro=3697" in source_by_layer["Histórico oficial"]["uso"]
    assert "último=3700" in source_by_layer["Histórico oficial"]["uso"]
    assert "faltantes=0" in source_by_layer["Histórico oficial"]["uso"]
