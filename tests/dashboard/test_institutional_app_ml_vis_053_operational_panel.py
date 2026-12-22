from __future__ import annotations

import inspect

import pytest

import dashboard.institutional_app as institutional_app
from dashboard.institutional_build import BUILD_MARKER


def test_build_marker_v32() -> None:
    assert institutional_app.APP_BUILD == BUILD_MARKER


def test_central_ml_page_integrates_cockpit() -> None:
    source = inspect.getsource(institutional_app._render_central_ml_diagnostics_page)
    assert "render_ml_calibration_cockpit" in source
    assert "render_ml_assistive_governance_section" in source


@pytest.fixture
def sqlite_db_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "DATABASE_URL",
        "LOTOIA_DATABASE_URL",
        "LOTOIA_DATABASE_POOLER_URL",
        "DATABASE_PUBLIC_URL",
    ):
        monkeypatch.delenv(key, raising=False)
