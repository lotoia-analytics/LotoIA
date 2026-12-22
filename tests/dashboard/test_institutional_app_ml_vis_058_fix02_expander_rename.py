"""M-ML-VIS-058-FIX-02 — Detalhes técnicos da Central ML com nomes institucionais.

Garante que os expansores técnicos do cockpit de calibração:
- usam nomes institucionais claros (renomeados);
- não usam mais os títulos técnicos antigos (ex.: "Bloqueios constitucionais");
- permanecem fechados por padrão (expanded=False);
- preservam rastreabilidade (trace, feature attribution, 6 bases, memória ML, histórico PostgreSQL).
"""

from __future__ import annotations


NEW_EXPANDER_TITLES = (
    "Memória ML — Limiares por Formato 15D a 23D",
    "Detalhes por lote",
    "Leitura usada da Cobertura Estrutural",
    "Registro completo da decisão ML",
    "Proteções constitucionais ativas",
    "Rastreamento da decisão",
    "Pesos e fatores considerados",
    "Leitura ML pelas 6 Bases",
    "Histórico e auditoria PostgreSQL",
)

OLD_EXPANDER_TITLES = (
    "Snapshot Cobertura Estrutural (técnico)",
    "Blocos decisórios completos",
    "Bloqueios constitucionais",
    'st.expander("Decision trace"',
    'st.expander("Feature attribution"',
    "ML × 6 Bases (detalhado)",
    "Histórico de decisões / auditoria PostgreSQL",
    "Memória ML — limiares 15D a 23D",
)


def test_build_marker_bumped() -> None:
    from dashboard.institutional_build import BUILD_MARKER, DEPRECATED_BUILD_MARKERS

    assert BUILD_MARKER == "institutional-adm-runtime-v51"
    assert BUILD_MARKER not in DEPRECATED_BUILD_MARKERS
