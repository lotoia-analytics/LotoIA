from __future__ import annotations

import inspect

import pytest

import dashboard.institutional_app as institutional_app
from dashboard.institutional_build import BUILD_MARKER
from lotoia.governance.lei15_core_002_sovereign import ENV_GENERATION_ENABLED


def test_institutional_app_imports() -> None:
    assert institutional_app.APP_BUILD == BUILD_MARKER


def test_central_ml_page_integrates_governance_section() -> None:
    source = inspect.getsource(institutional_app._render_central_ml_diagnostics_page)
    assert "render_ml_calibration_cockpit" in source
    assert "render_ml_assistive_governance_section" in source
    assert "Diagnóstico ML observacional" in source


def test_m_vis_031_regression_blocks_generation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV_GENERATION_ENABLED, "0")
    result = institutional_app._run_clean_law15_generation(requested_count=5)
    assert result["blocked"] is True
    assert result["games"] == []


def test_m_vis_033_regression_core_002_route_redirects_to_governance() -> None:
    assert institutional_app.PAGE_TARGETS["Núcleo Lei 15 — CORE_002"] == "governance_read_only"


def test_m_lei15_003_regression_sovereign_helpers_exist() -> None:
    assert callable(institutional_app._invoke_sovereign_adm_generate_best_games)
