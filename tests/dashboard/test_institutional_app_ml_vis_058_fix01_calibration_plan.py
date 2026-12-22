from __future__ import annotations



from dashboard.institutional_build import BUILD_MARKER
def _rich_metrics() -> dict[str, object]:
    return {
        "similaridade_media": 0.72,
        "sobreposicao_maxima": 14,
        "quase_repetidos": 30,
        "diversity_score": 0.0,
        "dezenas_subcobertas": 3,
        "dezenas_subcobertas_list": ["07", "11", "23"],
        "prefixos_sufixos_viciados": True,
        "prefixo_viciado": True,
        "sufixo_viciado": True,
        "prefixo_mais_gerado": "01-02-03",
        "sufixo_mais_gerado": "23-24-25",
        "total_jogos": 50,
        "desempenho_13_hits": 0,
        "desempenho_14_hits": 0,
    }


def test_build_marker_v40() -> None:
    assert BUILD_MARKER == "institutional-adm-runtime-v51"
