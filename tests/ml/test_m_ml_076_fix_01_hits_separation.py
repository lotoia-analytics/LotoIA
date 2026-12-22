"""M-ML-076-FIX-01 — hits 13/14/15 fora do veredito estrutural e liberação."""

from __future__ import annotations

from typing import Any

from dashboard.institutional_build import BUILD_MARKER
from lotoia.ml.ml_operational_verdict import (
    HITS_SEPARATION_MISSION_ID,
    VERDICT_APROVADO,
    VERDICT_PRECISA_CALIBRAR,
    VERDICT_REPROVADO,
    build_structural_verdict_hits_separation_trace,
    evaluate_ml_operational_verdict,
)
from lotoia.statistics.overlap_format_thresholds import evaluate_format_overlap_verdict
def _edge_metrics(*, hits_13: int, hits_14: int = 0, hits_15: int = 0) -> dict[str, Any]:
    """Cenário limítrofe da auditoria M-ML-076-AUDIT-00 (sim=0,56, QR=2)."""
    return {
        "similaridade_media": 0.56,
        "sobreposicao_maxima": 10,
        "quase_repetidos_criticos": 2,
        "pares_em_atencao": 4,
        "dezenas_subcobertas": 0,
        "diversity_score": 0.44,
        "total_jogos": 20,
        "desempenho_13_hits": hits_13,
        "desempenho_14_hits": hits_14,
        "desempenho_15_hits": hits_15,
        "formatos_analisados": [15],
        "primary_format_size": 15,
    }


def _format_analyses() -> list[dict[str, Any]]:
    return [
        evaluate_format_overlap_verdict(
            15,
            10,
            {"similaridade_media": 0.56, "quase_repetidos": 2},
        ),
    ]


def test_build_marker_v78_hits_separation() -> None:
    assert BUILD_MARKER == "institutional-adm-runtime-v83"


def test_separation_trace_fields() -> None:
    trace = build_structural_verdict_hits_separation_trace()
    assert trace["structural_verdict_ignores_hits"] is True
    assert trace["hits_evaluation_scope"] == "historical_analytics_only"
    assert trace["hit_metrics_excluded_from_release"] is True
    assert trace["m_ml_076_fix_01_applied"] is True
    assert trace["hits_separation_mission_id"] == HITS_SEPARATION_MISSION_ID


def test_counterfactual_same_structure_hits_zero_vs_positive() -> None:
    """Mesma estrutura: hits=0 e hits>=1 devem produzir mesmo veredito estrutural."""
    base = _edge_metrics(hits_13=0)
    with_hits = _edge_metrics(hits_13=3, hits_14=1, hits_15=1)
    formats = _format_analyses()

    zero_payload = evaluate_ml_operational_verdict(base, format_analyses=formats)
    hits_payload = evaluate_ml_operational_verdict(with_hits, format_analyses=formats)

    assert zero_payload["ml_verdict"] == hits_payload["ml_verdict"]
    assert zero_payload["official_release_allowed"] == hits_payload["official_release_allowed"]
    assert zero_payload["ml_verdict"] == VERDICT_APROVADO
    assert zero_payload["official_release_allowed"] is True
    assert "captura_ausente_redundancia" not in zero_payload["trace"]["rule_triggers"]
    assert "captura_ausente_redundancia" not in hits_payload["trace"]["rule_triggers"]


def test_zero_hits_not_penalized_on_borderline_structure() -> None:
    payload = evaluate_ml_operational_verdict(
        _edge_metrics(hits_13=0),
        format_analyses=_format_analyses(),
    )
    assert payload["ml_verdict"] == VERDICT_APROVADO
    assert payload["official_release_allowed"] is True
    reason = str(payload.get("motivo_principal") or payload.get("ml_verdict_reason") or "").lower()
    for forbidden in ("captura 13/14", "ausência de captura", "zero hits", "baixa força de captura"):
        assert forbidden not in reason


def test_high_redundancy_with_zero_hits_still_blocks_structurally() -> None:
    """Estrutura realmente crítica continua bloqueada — sem depender de hits."""
    metrics = {
        "similaridade_media": 0.58,
        "sobreposicao_maxima": 12,
        "quase_repetidos_criticos": 25,
        "pares_em_atencao": 18,
        "dezenas_subcobertas": 2,
        "diversity_score": 0.42,
        "total_jogos": 20,
        "desempenho_13_hits": 0,
        "desempenho_14_hits": 0,
        "desempenho_15_hits": 0,
        "formatos_analisados": [15],
        "primary_format_size": 15,
    }
    formats = [
        evaluate_format_overlap_verdict(
            15,
            12,
            {"similaridade_media": 0.58, "quase_repetidos": 25},
        ),
    ]
    zero_hits = evaluate_ml_operational_verdict(metrics, format_analyses=formats)
    with_hits = evaluate_ml_operational_verdict(
        {**metrics, "desempenho_13_hits": 5},
        format_analyses=formats,
    )
    assert zero_hits["ml_verdict"] == with_hits["ml_verdict"]
    assert zero_hits["ml_verdict"] in {VERDICT_PRECISA_CALIBRAR, VERDICT_REPROVADO}
    assert not zero_hits["official_release_allowed"]
    assert "captura_ausente" not in str(zero_hits.get("ml_verdict_reason") or "").lower()


def test_verdict_payload_includes_separation_trace() -> None:
    payload = evaluate_ml_operational_verdict(_edge_metrics(hits_13=0), format_analyses=_format_analyses())
    assert payload["structural_verdict_ignores_hits"] is True
    assert payload["m_ml_076_fix_01_applied"] is True
    assert payload["trace"]["hit_metrics_excluded_from_release"] is True
    snapshot_hits = payload["metrics_snapshot"]
    assert snapshot_hits["desempenho_13_hits"] == 0


def test_card_structure_diagnostics_still_exposes_hits() -> None:
    from lotoia.statistics.card_structure import analyze_stuck_games

    official = list(range(1, 16))
    games = [{"numbers": official, "hits": 13}]
    payload = analyze_stuck_games(games, official_numbers=official)
    assert len(payload["jogos_com_13_hits"]) == 1
