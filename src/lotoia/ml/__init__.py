from __future__ import annotations

from importlib import import_module
from typing import Any

__all__ = [
    "InterpretableLinearScoreML",
    "ScoreMLResult",
    "attach_score_ml",
    "calibrate_linear_score_ml",
    "default_calibration_config",
    "extract_score_ml_features",
    "ensure_calibration",
    "ml_heartbeat",
    "migrate_score_ml_snapshot",
    "activate_score_ml_runtime",
    "score_ml_games",
    "supervised_rerank_games",
]

_EXPORTS: dict[str, tuple[str, str]] = {
    "InterpretableLinearScoreML": ("lotoia.ml.score_ml", "InterpretableLinearScoreML"),
    "ScoreMLResult": ("lotoia.ml.score_ml", "ScoreMLResult"),
    "attach_score_ml": ("lotoia.ml.score_ml", "attach_score_ml"),
    "calibrate_linear_score_ml": ("lotoia.ml.score_ml", "calibrate_linear_score_ml"),
    "default_calibration_config": ("lotoia.ml.score_ml", "default_calibration_config"),
    "extract_score_ml_features": ("lotoia.ml.score_ml", "extract_score_ml_features"),
    "ensure_calibration": ("lotoia.ml.score_ml", "ensure_calibration"),
    "ml_heartbeat": ("lotoia.ml.score_ml", "ml_heartbeat"),
    "migrate_score_ml_snapshot": ("lotoia.ml.score_ml", "migrate_score_ml_snapshot"),
    "score_ml_games": ("lotoia.ml.score_ml", "score_ml_games"),
    "supervised_rerank_games": ("lotoia.ml.score_ml", "supervised_rerank_games"),
    "activate_score_ml_runtime": ("lotoia.ml.governance", "activate_score_ml_runtime"),
}


def __getattr__(name: str) -> Any:
    if name not in _EXPORTS:
        raise AttributeError(name)
    module_name, attr_name = _EXPORTS[name]
    module = import_module(module_name)
    value = getattr(module, attr_name)
    globals()[name] = value
    return value
