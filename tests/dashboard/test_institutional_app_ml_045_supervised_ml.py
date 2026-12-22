from __future__ import annotations

import inspect

import pytest

import dashboard.institutional_app as institutional_app
import dashboard.public_app as public_app
import dashboard.public_surface as public_surface
from dashboard.institutional_build import BUILD_MARKER
from lotoia.governance.lei15_core_002_sovereign import ENV_GENERATION_ENABLED


def test_institutional_app_build_v19() -> None:
    assert institutional_app.APP_BUILD == BUILD_MARKER


def test_public_app_does_not_run_operational_ml(monkeypatch: pytest.MonkeyPatch) -> None:
    source = inspect.getsource(public_surface.render_public_app)
    assert "generate_best_games" not in source
    assert "institutional_supervised_ml" not in source
    monkeypatch.delenv("LOTOIA_DASHBOARD_MODE", raising=False)
    calls: list[str] = []
    monkeypatch.setattr(public_app, "_configure_public_page", lambda: None)
    monkeypatch.setattr(public_app, "_render_public_boot_marker", lambda: None)
    monkeypatch.setattr(public_app, "render_public_app", lambda **k: calls.append("public"))
    monkeypatch.setattr(public_app, "render_institutional_adm", lambda: calls.append("adm"))
    public_app.main()
    assert calls == ["public"]


def test_lei15a_has_no_operational_effect() -> None:
    from lotoia.governance.lei15_core_002_sovereign import lei15a_operational_gate

    gate = lei15a_operational_gate()
    assert gate["open_15a"] is False


def test_governance_mission_registry_includes_m_ml_045() -> None:
    from dashboard import institutional_governance

    mission_ids = {row["id"] for row in institutional_governance.MISSION_ROWS}
    assert "M-ML-045" in mission_ids


def test_m_ger_044_regression_sovereign_generation_still_active(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from dashboard import institutional_sovereign_generation as sovereign_gen

    monkeypatch.delenv(ENV_GENERATION_ENABLED, raising=False)
    assert sovereign_gen.is_adm_sovereign_generation_active() is True


def test_m_lei15_003_regression_batch_label_none_rejected() -> None:
    with pytest.raises(RuntimeError, match="batch_label=None"):
        institutional_app._resolve_adm_sovereign_batch_label(None)
