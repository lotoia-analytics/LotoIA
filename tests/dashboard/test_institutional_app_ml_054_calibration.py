from __future__ import annotations


import pytest

import dashboard.institutional_app as institutional_app
from dashboard.institutional_build import BUILD_MARKER
from lotoia.governance.lei15_core_002_sovereign import BATCH_LABEL
from lotoia.ml.supervised_output_calibration import (
    CALIBRATION_ENGINE_ROLE,
    apply_supervised_output_calibration,
)


def test_build_marker_v34() -> None:
    assert institutional_app.APP_BUILD == BUILD_MARKER


def test_persist_generation_history_wires_calibration_bundle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    def _fake_persist(**kwargs):
        captured.update(kwargs)
        return {"generation_event_id": 99}

    def _fake_expand(games, _fmt):
        return list(games)

    def _fake_matrix(*_args, **_kwargs):
        return [{"row": 1}]

    def _fake_rows(games):
        return [{"game": 1} for _ in games]

    def _fake_contract(**_kwargs):
        return {"persistence_allowed": True}

    monkeypatch.setattr(institutional_app, "_persist_generation_snapshot", _fake_persist)
    monkeypatch.setattr(institutional_app, "_expand_generation_games_for_format", _fake_expand)
    monkeypatch.setattr(institutional_app, "build_institutional_matrix_rows", _fake_matrix)
    monkeypatch.setattr(
        institutional_app,
        "_build_games_table_rows_from_generation_games",
        _fake_rows,
    )
    monkeypatch.setattr(
        institutional_app,
        "validate_lei15_lei15a_runtime_contract",
        lambda **_kwargs: {"persistence_allowed": True},
    )
    monkeypatch.setattr(institutional_app, "_load_latest_contest_summary", lambda: None)
    monkeypatch.setattr(institutional_app, "_attach_operational_generation_label", lambda x: x)

    _, calibration_bundle = apply_supervised_output_calibration(
        [
            {
                "numbers": list(range(1, 16)),
                "profile_score": 12.0,
                "score_ml": 0.4,
                "core_numbers": list(range(1, 16)),
                "final_card_numbers": list(range(1, 16)),
            }
        ],
        ml_enabled=True,
    )
    result = {
        "games": [
            {
                "numbers": list(range(1, 16)),
                "core_numbers": list(range(1, 16)),
                "final_card_numbers": list(range(1, 16)),
                "calibration_applied": True,
                "score_ml": 0.4,
                "ml_enabled": True,
            }
        ],
        "ml_enabled": True,
        "requested_count": 1,
        "calibration_bundle": calibration_bundle,
        "calibration_applied": True,
        "calibration_engine_role": CALIBRATION_ENGINE_ROLE,
        "commander_report": {"status_comandante_saida": "APROVADO"},
        "seed": 1,
        "batch_id": "test-batch",
        "analysis_batch_label": BATCH_LABEL,
    }
    snapshot = institutional_app._persist_clean_law15_generation_history(
        result=result,
        selected_card_format=15,
    )
    assert snapshot.get("generation_event_id") == 99
    context = dict(captured.get("generation_context") or {})
    assert context.get("calibration_applied") is True
    assert context.get("calibration_engine_role") == CALIBRATION_ENGINE_ROLE
    assert context.get("decision_trace")
    assert context.get("calibration_decision_trace")
    assert context.get("calibration_feature_attribution")


def test_basic_generator_exports_calibration_in_payload(
    monkeypatch: pytest.MonkeyPatch,
    sovereign_generation_enabled,
) -> None:
    from lotoia.generator.basic_generator import generate_best_games

    pool = [
        {
            "numbers": [1, 2, 3, 4, 5, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24],
            "profile_score": 10.0,
            "final_score": {"final_score": 10.0},
        }
    ]

    def _mock_pool(pool_size, *, seed, history, config):
        return [dict(pool[0]) for _ in range(max(pool_size, 3))]

    def _mock_compose(games, count, config, *, game_size=15):
        return list(games[:count])

    monkeypatch.setattr(
        "lotoia.generation.lei15_core_002.build_sovereign_pool",
        _mock_pool,
    )
    monkeypatch.setattr(
        "lotoia.generation.lei15_core_002.compose_sovereign_gp",
        _mock_compose,
    )
    monkeypatch.setenv("LOTOIA_ML_OUTPUT_CALIBRATION_ENABLED", "1")

    payload = generate_best_games(
        count=1,
        seed=7,
        batch_label=BATCH_LABEL,
        ml_enabled=True,
    )
    assert payload.get("calibration_applied") is True
    assert payload.get("calibration_bundle", {}).get("calibration_applied") is True
