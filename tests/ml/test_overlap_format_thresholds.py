from __future__ import annotations


import pytest

from dashboard.institutional_build import BUILD_MARKER
from lotoia.statistics.overlap_format_thresholds import (
    LEVEL_CRITICO,
    LEVEL_RUIM,
    MISSION_ID,
    SUPPORTED_FORMAT_SIZES,
    build_format_overlap_threshold,
    build_ml_format_aware_memory,
    build_overlap_format_memory,
    build_per_format_overlap_analysis,
    classify_overlap_for_format,
    evaluate_format_overlap_verdict,
)
def test_build_marker_v56() -> None:
    assert BUILD_MARKER == "institutional-adm-runtime-v57"


@pytest.mark.parametrize(
    ("game_size", "bom_max", "atencao", "ruim", "critico"),
    [
        (15, 12, 13, 14, 15),
        (16, 13, 14, 15, 16),
        (17, 14, 15, 16, 17),
        (18, 15, 16, 17, 18),
        (19, 16, 17, 18, 19),
        (20, 17, 18, 19, 20),
        (21, 18, 19, 20, 21),
        (22, 19, 20, 21, 22),
        (23, 20, 21, 22, 23),
    ],
)
def test_format_thresholds_15d_to_23d(
    game_size: int,
    bom_max: int,
    atencao: int,
    ruim: int,
    critico: int,
) -> None:
    threshold = build_format_overlap_threshold(game_size)
    assert threshold["bom_max"] == bom_max
    assert threshold["atencao"] == atencao
    assert threshold["ruim"] == ruim
    assert threshold["critico"] == critico


def test_overlap_memory_registers_all_formats() -> None:
    memory = build_overlap_format_memory()
    assert memory["mission_id"] == MISSION_ID
    assert len(memory["thresholds"]) == len(SUPPORTED_FORMAT_SIZES)
    assert memory["supported_formats"] == [f"{size}D" for size in SUPPORTED_FORMAT_SIZES]


def test_ml_format_aware_memory_unified() -> None:
    memory = build_ml_format_aware_memory()
    assert memory["mission_id"] == "M-ML-067"
    assert memory["legacy_rule"]["near_duplicate_overlap_fixed"] == 13
    assert len(memory["similarity_memory"]["format_thresholds"]) == len(SUPPORTED_FORMAT_SIZES)


def test_overlap_equal_format_size_is_critical() -> None:
    for size in SUPPORTED_FORMAT_SIZES:
        result = classify_overlap_for_format(size, size)
        assert result["level"] == LEVEL_CRITICO
        assert "CRÍTICO" in result["verdict"]


def test_overlap_n_minus_one_is_ruim() -> None:
    for size in SUPPORTED_FORMAT_SIZES:
        result = classify_overlap_for_format(size - 1, size)
        assert result["level"] == LEVEL_RUIM


def test_17d_critical_clone_verdict_example() -> None:
    verdict = evaluate_format_overlap_verdict(
        17,
        17,
        {
            "similaridade_media": 0.62,
            "quase_repetidos": 100,
            "diversity_score": 0.38,
        },
    )
    assert verdict["level"] == LEVEL_CRITICO
    assert "17D" in verdict["verdict"]
    assert "Penalizar overlap extremo" in verdict["recommended_action"]


def test_per_format_analysis_from_payload() -> None:
    payload = {
        "summary": {"formatos_analisados": [17], "total_jogos": 10},
        "redundancia_por_formato": {
            "17": {
                "sobreposicao_maxima": 17,
                "similaridade_media_entre_jogos": 0.65,
                "cartoes_quase_repetidos": 4,
            }
        },
    }
    analyses = build_per_format_overlap_analysis(payload, {"sobreposicao_maxima": 17})
    assert len(analyses) == 1
    assert analyses[0]["formato"] == "17D"
    assert analyses[0]["level"] == LEVEL_CRITICO
