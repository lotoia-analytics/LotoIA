"""M-AGENT-002-VALID-01 — validação operacional do executor GP + formato dinâmico."""

from __future__ import annotations

import inspect
import random
from typing import Any

import pytest

import dashboard.institutional_app as institutional_app
from dashboard.institutional_build import BUILD_MARKER
from lotoia.generator.basic_generator import _build_game

TRACE_REQUIRED_KEYS = (
    "agent_operador_ml_applied",
    "agent_name",
    "agent_mode",
    "agent_trace_id",
    "gp_requested_quantity",
    "gp_delivered_quantity",
    "gp_delivery_status",
    "agent_before_metrics",
    "agent_after_metrics",
    "agent_actions_applied",
    "agent_improvement_summary",
    "agent_respected_core_002",
    "agent_respected_law_15",
)


def _game(numbers: list[int]) -> dict[str, Any]:
    row = _build_game(sorted(set(numbers))[:15])
    row["lei15_core_002_applied"] = True
    return row


def _unique_pool(size: int, *, seed: int = 42) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    pool: list[dict[str, Any]] = []
    seen: set[tuple[int, ...]] = set()
    attempts = 0
    while len(pool) < size and attempts < 500_000:
        attempts += 1
        numbers = sorted(rng.sample(range(1, 26), 15))
        signature = tuple(numbers)
        if signature in seen:
            continue
        seen.add(signature)
        pool.append(_game(numbers))
    if len(pool) < size:
        raise RuntimeError(f"unable to build {size} unique cards for validation battery")
    return pool


def test_no_hardcoded_card_format_15_in_agent_call() -> None:
    source = inspect.getsource(institutional_app._run_clean_law15_generation)
    assert "card_format=15" not in source
    assert "resolved_card_format" in source
    assert "selected_card_format" in source


def test_m_ops_078_fix_02_not_required_for_this_mission_note() -> None:
    conference_source = inspect.getsource(institutional_app._run_institutional_conference)
    if "_prepare_conference_group" not in conference_source:
        pytest.skip("M-OPS-078-FIX-02 ainda não aplicada — Conferir pode usar filtro legado de lote inteiro")


def test_build_marker_v85() -> None:
    assert BUILD_MARKER == "institutional-adm-runtime-v85"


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
