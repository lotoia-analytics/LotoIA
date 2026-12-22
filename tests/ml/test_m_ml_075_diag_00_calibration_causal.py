"""M-ML-075-DIAG-00 — auditoria causal calibração → geração seguinte (read-only)."""

from __future__ import annotations

import inspect

def test_no_functional_generator_changes() -> None:
    from lotoia.generator import basic_generator

    source = inspect.getsource(basic_generator.generate_best_games)
    assert "M-ML-075" not in source
