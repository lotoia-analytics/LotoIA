"""Conferir Resultados: lote liberado, mesmo em parte, é conferido inteiro."""

from __future__ import annotations

import inspect

import pytest

import dashboard.institutional_app as institutional_app
from dashboard.institutional_build import BUILD_MARKER
from tests.operations.test_m_ops_078_partial_game_promotion import (
    _mock_policy_audit,
)


@pytest.fixture
def mock_policy_audit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "lotoia.operations.partial_game_promotion.analyze_batch_structural_policy_15d",
        _mock_policy_audit,
    )


def test_run_institutional_conference_does_not_gate_by_whole_lot_only() -> None:
    source = inspect.getsource(institutional_app._run_institutional_conference)
    assert "_prepare_conference_group" in source
    assert 'if bool(group.get("is_official_conference_eligible"' not in source


def test_official_conference_loader_uses_prepare_helper() -> None:
    source = inspect.getsource(institutional_app._load_official_conference_generation_groups)
    assert "_prepare_conference_group" in source
    assert "_is_group_conference_selectable" in source


def test_build_marker_unchanged_for_hotfix() -> None:
    assert BUILD_MARKER == "institutional-adm-runtime-v84"


def test_governance_contract_check_passes() -> None:
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    proc = subprocess.run(
        [sys.executable, str(root / "scripts" / "checks" / "governance_contract_check.py")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
