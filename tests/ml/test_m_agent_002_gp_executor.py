"""M-AGENT-002 — agent_operador_ml executor autônomo local pré-entrega do GP."""

from __future__ import annotations

from typing import Any

from dashboard.institutional_build import BUILD_MARKER
from lotoia.generator.basic_generator import _build_game
from lotoia.statistics.card_structure import compute_suffix, format_dezena_group


def _game(numbers: list[int]) -> dict[str, Any]:
    row = _build_game(sorted(set(numbers))[:15])
    row["lei15_core_002_applied"] = True
    return row


def _distinct_pool(count: int, *, offset: int = 0) -> list[dict[str, Any]]:
    pool: list[dict[str, Any]] = []
    for index in range(count):
        base = ((index + offset) * 3) % 20
        numbers = sorted({((base + step * 2 + offset) % 25) + 1 for step in range(15)})
        pool.append(_game(numbers))
    return pool


def _suffix_for(numbers: list[int]) -> str:
    return format_dezena_group(compute_suffix(sorted(numbers), 3))


def _with_shared_suffix(pool: list[dict[str, Any]], suffix_numbers: tuple[int, int, int]) -> list[dict[str, Any]]:
    adjusted: list[dict[str, Any]] = []
    for index, game in enumerate(pool):
        numbers = sorted(
            {
                ((index + step) % 20) + 1
                for step in range(12)
            }
            | set(suffix_numbers)
        )
        while len(numbers) < 15:
            candidate = (len(numbers) + index + 5) % 25 + 1
            if candidate not in numbers:
                numbers.append(candidate)
        adjusted.append(_game(sorted(numbers)[:15]))
    return adjusted


def _with_shared_prefix(pool: list[dict[str, Any]]) -> list[dict[str, Any]]:
    adjusted: list[dict[str, Any]] = []
    for index, game in enumerate(pool):
        numbers = sorted({1, 2, 3, *((((index + step) % 20) + 4) for step in range(12))})
        adjusted.append(_game(numbers[:15]))
    return adjusted


def _with_shared_triple(pool: list[dict[str, Any]]) -> list[dict[str, Any]]:
    adjusted: list[dict[str, Any]] = []
    for index in range(len(pool)):
        numbers = sorted({1, 2, 3, *(((index + step) % 20) + 4 for step in range(12))})
        adjusted.append(_game(numbers[:15]))
    return adjusted


def test_build_marker_v84() -> None:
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
