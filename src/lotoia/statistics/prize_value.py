"""Valor do prêmio de um cartão, pelos valores que a Caixa publicou no concurso."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from math import comb
from typing import Any

BET_SIZE = 15
PRIZE_TIERS = range(11, BET_SIZE + 1)


def parse_contest_prizes(metadata: str | Mapping[str, Any] | None) -> dict[int, float]:
    """Valor pago por acertos (11 a 15). Faixa sem valor publicado fica de fora."""
    if isinstance(metadata, str):
        try:
            metadata = json.loads(metadata or "{}")
        except ValueError:
            return {}
    rows = metadata.get("listaRateioPremio") if isinstance(metadata, Mapping) else None
    prizes: dict[int, float] = {}
    for row in rows or []:
        # A faixa 1 é a de 15 acertos e a 5, a de 11.
        hits = BET_SIZE + 1 - int(row.get("faixa") or 0)
        value = float(row.get("valorPremio") or 0)
        if hits in PRIZE_TIERS and value > 0:
            prizes[hits] = value
    return prizes


def card_prize(card_size: int, hits: int, prizes: Mapping[int, float]) -> float | None:
    """Soma dos prêmios de todas as apostas de 15 dezenas contidas no cartão.

    None quando falta o valor de alguma faixa que o cartão ganhou.
    """
    total = 0.0
    for tier in PRIZE_TIERS:
        bets = comb(hits, tier) * comb(card_size - hits, BET_SIZE - tier)
        if not bets:
            continue
        if tier not in prizes:
            return None
        total += bets * prizes[tier]
    return round(total, 2)


def total_prize(values: Iterable[float | None]) -> float | None:
    """Soma; None se algum valor ainda não é conhecido."""
    known = list(values)
    if any(value is None for value in known):
        return None
    return round(sum(value for value in known if value is not None), 2)


def format_brl(value: float | None) -> str:
    if value is None:
        return "a divulgar"
    return "R$ " + f"{value:,.2f}".translate(str.maketrans(",.", ".,"))
