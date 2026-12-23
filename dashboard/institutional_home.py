"""Painel Inicial: o resultado mais recente em destaque."""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

import streamlit as st

from lotoia.operations.lot_cards import LotCards, LotCheck
from lotoia.statistics.lot_report import PRIZE_HITS
from lotoia.statistics.prize_value import card_prize, format_brl, total_prize

MAX_CARDS_SHOWN = 10
BAR_HEIGHT = 120


@dataclass(frozen=True)
class PrizedCard:
    lot_id: int
    card: int
    hits: int
    numbers: tuple[int, ...]


@dataclass(frozen=True)
class LatestResult:
    """Todos os lotes conferidos no concurso mais recente."""

    contest: int
    lots: int
    cards: int
    hits: dict[int, int]
    prized: tuple[PrizedCard, ...]

    @property
    def prized_total(self) -> int:
        return sum(count for hits, count in self.hits.items() if hits >= PRIZE_HITS)


def latest_result(
    lots: Sequence[LotCards], checks: dict[int, LotCheck]
) -> LatestResult | None:
    if not checks:
        return None
    contest = max(check.contest for check in checks.values())
    checked = {
        lot_id: check for lot_id, check in checks.items() if check.contest == contest
    }
    prized = [
        PrizedCard(lot.lot_id, index, hits, card)
        for lot in lots
        if lot.lot_id in checked and len(checked[lot.lot_id].hits) == len(lot.cards)
        for index, (card, hits) in enumerate(
            zip(lot.cards, checked[lot.lot_id].hits, strict=True), start=1
        )
        if hits >= PRIZE_HITS
    ]
    return LatestResult(
        contest=contest,
        lots=len(checked),
        cards=sum(len(check.hits) for check in checked.values()),
        hits=dict(Counter(hits for check in checked.values() for hits in check.hits)),
        prized=tuple(sorted(prized, key=lambda c: (-c.hits, -c.lot_id, c.card))),
    )


def result_headline(result: LatestResult | None) -> str:
    if result is None:
        return "Nenhum lote conferido ainda."
    if not result.prized_total:
        return "Nenhum cartão premiado."
    best = max(result.hits)
    if result.prized_total == 1:
        return f"1 cartão premiado, com {best} acertos."
    return f"{result.prized_total} cartões premiados. O melhor fez {best} acertos."


def prize_of(card: PrizedCard, prizes: Mapping[int, float]) -> float | None:
    return card_prize(len(card.numbers), card.hits, prizes)


def prize_line(result: LatestResult | None, prizes: Mapping[int, float]) -> str:
    """Soma dos prêmios dos cartões premiados do concurso; vazio sem prêmio."""
    if result is None or not result.prized:
        return ""
    total = total_prize(prize_of(card, prizes) for card in result.prized)
    if total is None:
        return "Valor do prêmio a divulgar."
    return f"Valor do prêmio: {format_brl(total)}"


def _count(cards: int) -> str:
    return "1 cartão" if cards == 1 else f"{cards} cartões"


def waiting_lots(
    lots: Sequence[LotCards], checks: dict[int, LotCheck], checkable: Collection[int]
) -> list[LotCards]:
    return [
        lot for lot in lots if lot.lot_id in checkable and lot.lot_id not in checks
    ]


def lot_ready_to_check(
    waiting: Sequence[LotCards], latest_contest: int | None
) -> LotCards | None:
    """O lote do quadro, quando é um só e o concurso dele já saiu."""
    if len(waiting) != 1 or not latest_contest:
        return None
    lot = waiting[0]
    ready = lot.target_contest and lot.target_contest <= latest_contest
    return lot if ready else None


def waiting_message(
    waiting: Sequence[LotCards], latest_contest: int | None
) -> tuple[str, str]:
    """Título e texto do quadro de lotes a conferir."""
    if not waiting:
        return "Nenhum lote a conferir", "Todos os lotes já foram conferidos."
    cards = sum(len(lot.cards) for lot in waiting)
    if len(waiting) > 1:
        return (
            f"{len(waiting)} lotes a conferir",
            f"São {_count(cards)}. Confira cada lote depois do sorteio dele.",
        )
    lot = waiting[0]
    detail = f"{_count(cards)} de {lot.card_size} dezenas"
    if not lot.target_contest:
        return f"Lote {lot.lot_id} a conferir", f"{detail}."
    if lot_ready_to_check(waiting, latest_contest):
        return (
            f"Lote {lot.lot_id} já pode ser conferido",
            f"{detail}, para o concurso {lot.target_contest}.",
        )
    return (
        f"Lote {lot.lot_id} espera o concurso {lot.target_contest}",
        f"{detail}, para conferir depois do sorteio.",
    )


def _balls(numbers: Sequence[int], drawn: Collection[int]) -> str:
    return "".join(
        f'<span class="lotoia-ball{" lotoia-ball-hit" if number in drawn else ""}">'
        f"{number:02d}</span>"
        for number in numbers
    )


def _bars(hits: dict[int, int]) -> str:
    counts = {value: hits.get(value, 0) for value in range(PRIZE_HITS, 16)}
    top = max(counts.values()) or 1
    return "".join(
        '<div class="lotoia-hero-bar">'
        f"<strong>{count}</strong>"
        f'<div style="height:{max(3, round(BAR_HEIGHT * count / top))}px"></div>'
        f"<span>{value}</span></div>"
        for value, count in counts.items()
    )


def hero_html(
    result: LatestResult | None,
    drawn: Sequence[int],
    latest_contest: int | None,
    prizes: Mapping[int, float],
) -> str:
    """Faixa azul do topo. Só recebe números, então não há texto a escapar."""
    lines = []
    if result:
        lot_word = "lote conferido" if result.lots == 1 else "lotes conferidos"
        lines.append(
            f"Concurso {result.contest}: {result.lots} {lot_word}, "
            f"{_count(result.cards)}"
        )
    if latest_contest and (result is None or latest_contest != result.contest):
        lines.append(f"Último concurso oficial: {latest_contest}")
    chart = (
        f'<div class="lotoia-hero-chart"><div>{_bars(result.hits)}</div>'
        "<p>Cartões por número de acertos</p></div>"
        if result and result.prized_total
        else ""
    )
    value = prize_line(result, prizes)
    value_html = f'<div class="lotoia-hero-prize">{value}</div>' if value else ""
    return (
        '<div class="lotoia-hero"><div class="lotoia-hero-text">'
        + "".join(f"<p>{line}</p>" for line in lines)
        + f'<div class="lotoia-hero-title" role="heading" aria-level="1">'
        f"{result_headline(result)}</div>{value_html}"
        f'<div class="lotoia-balls">{_balls(drawn, ())}</div></div>{chart}</div>'
    )


def prized_cards_html(
    result: LatestResult, drawn: Collection[int], prizes: Mapping[int, float]
) -> str:
    return "".join(
        '<div class="lotoia-prized">'
        f"<strong>Lote {card.lot_id}, cartão {card.card}</strong>"
        f"<em>{card.hits} acertos</em>"
        f'<span class="lotoia-prize">{format_brl(prize_of(card, prizes))}</span>'
        f'<div class="lotoia-balls">{_balls(card.numbers, drawn)}</div></div>'
        for card in result.prized[:MAX_CARDS_SHOWN]
    )


def render_prized_cards(
    result: LatestResult | None, drawn: Collection[int], prizes: Mapping[int, float]
) -> None:
    if result is None or not result.prized:
        return
    st.markdown("### Cartões premiados")
    st.markdown(prized_cards_html(result, drawn, prizes), unsafe_allow_html=True)
    hidden = len(result.prized) - MAX_CARDS_SHOWN
    if hidden > 0:
        st.caption(f"Mais {hidden} no Histórico.")
