"""Contagem de acertos por faixa, usada na conferência e na simulação."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any


def decompose_hit_counts(hits: Sequence[int | None]) -> dict[str, Any]:
    """Conta quantos jogos fizeram cada pontuação (0 a 15) e os acumulados de 11 a 14."""
    histogram = {str(index): 0 for index in range(16)}
    for hit in hits:
        if hit is not None:
            histogram[str(max(0, min(15, int(hit))))] += 1
    counts: dict[str, Any] = {
        "hit_histogram": histogram,
        "count_10": histogram["10"],
        "count_15": histogram["15"],
    }
    for hits_value in range(10, 16):
        counts[f"count_{hits_value}_exact"] = histogram[str(hits_value)]
    for hits_value in range(11, 15):
        counts[f"count_{hits_value}_plus"] = sum(
            histogram[str(index)] for index in range(hits_value, 16)
        )
    return counts
