"""Calendário de sorteios da Lotofácil e o concurso em que o cliente ainda pode apostar."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from lotoia.clients.conference_utils import resolve_next_target_contest
from lotoia.database.contest_repository import ContestRepository
from lotoia.database.database import DEFAULT_DATABASE_PATH

SAO_PAULO = ZoneInfo("America/Sao_Paulo")
SATURDAY, SUNDAY = 5, 6
# Desde 19/07/2026 o sorteio de sábado passou para domingo de manhã.
WEEKDAY_DRAW = time(21, 0)
SUNDAY_DRAW = time(11, 0)
CHRISTMAS_EVE_DRAW = time(17, 0)
# As apostas simples fecham uma hora antes do sorteio; para o de domingo, às 22h de sábado.
BETS_CLOSE_BEFORE = timedelta(hours=1)
SUNDAY_BETS_CLOSE = time(22, 0)
# Dias sem sorteio, como (dia, mês).
FIXED_HOLIDAYS = {(1, 1), (21, 4), (1, 5), (12, 10), (2, 11), (20, 11), (25, 12), (31, 12)}
# Carnaval (segunda e terça), Sexta-feira Santa e Corpus Christi, em dias a partir da Páscoa.
EASTER_OFFSETS = (-48, -47, -2, 60)
# O resultado entra em poucas horas. Se depois disto ele não veio, a Caixa não fez o sorteio
# previsto (adiamento, semana da Independência), e vale o que está no banco.
RESULT_DELAY_LIMIT = timedelta(hours=15)


def _now() -> datetime:
    return datetime.now(UTC)


def _easter(year: int) -> date:
    """Domingo de Páscoa pelo algoritmo gregoriano anônimo."""
    a, b, c = year % 19, year // 100, year % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    k = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * k) // 451
    month, day = divmod(h + k - 7 * m + 114, 31)
    return date(year, month, day + 1)


def scheduled_draw(day: date) -> datetime | None:
    """Horário previsto do sorteio no dia; None quando não há sorteio."""
    if day.weekday() == SATURDAY or (day.day, day.month) in FIXED_HOLIDAYS:
        return None
    if (day - _easter(day.year)).days in EASTER_OFFSETS:
        return None
    if day.weekday() == SUNDAY:
        draw = SUNDAY_DRAW
    elif (day.day, day.month) == (24, 12):
        draw = CHRISTMAS_EVE_DRAW
    else:
        draw = WEEKDAY_DRAW
    return datetime.combine(day, draw, tzinfo=SAO_PAULO)


def bets_close(draw: datetime) -> datetime:
    """Fim das apostas simples para o sorteio."""
    if draw.weekday() == SUNDAY:
        return datetime.combine(draw.date() - timedelta(days=1), SUNDAY_BETS_CLOSE, tzinfo=SAO_PAULO)
    return draw - BETS_CLOSE_BEFORE


def next_open_draw(now: datetime | None = None) -> datetime:
    """Primeiro sorteio previsto que ainda aceita apostas simples."""
    now = now or _now()
    day = now.astimezone(SAO_PAULO).date()
    while True:
        draw = scheduled_draw(day)
        if draw is not None and now < bets_close(draw):
            return draw
        day += timedelta(days=1)


def _closed_without_result(latest_draw: date, now: datetime) -> bool:
    """Diz se as apostas do próximo concurso do banco já fecharam, com ou sem o sorteio feito."""
    today = now.astimezone(SAO_PAULO).date()
    for day in (today + timedelta(days=1), today, today - timedelta(days=1)):
        draw = scheduled_draw(day)
        if draw is None or not bets_close(draw) <= now < draw + RESULT_DELAY_LIMIT:
            continue
        if day.weekday() == SUNDAY and latest_draw == day - timedelta(days=1):
            continue  # Quando a Caixa sorteia no sábado, é no lugar do domingo.
        return latest_draw < day
    return False


def resolve_open_contest(db_path: Path = DEFAULT_DATABASE_PATH) -> int | None:
    """Próximo concurso que ainda aceita apostas."""
    target = resolve_next_target_contest(db_path)
    if target is None:
        return None
    latest = ContestRepository(db_path).get_official_history_contest(target - 1) or {}
    try:
        latest_draw = datetime.strptime(str(latest.get("data") or "").strip(), "%d/%m/%Y").date()
    except ValueError:
        return target
    return target + 1 if _closed_without_result(latest_draw, _now()) else target
