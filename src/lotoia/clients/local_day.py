"""O dia do cliente: vira à meia-noite de Brasília, embora o banco guarde os horários em UTC."""

from __future__ import annotations

from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

SAO_PAULO = ZoneInfo("America/Sao_Paulo")


def _now() -> datetime:
    return datetime.now(UTC)


def local_date(moment: datetime) -> date:
    return (moment if moment.tzinfo else moment.replace(tzinfo=UTC)).astimezone(SAO_PAULO).date()


def local_today() -> date:
    return local_date(_now())


def local_day_start() -> datetime:
    """Início do dia de hoje em Brasília, em UTC, para comparar com o que está no banco."""
    return datetime.combine(local_today(), time.min, tzinfo=SAO_PAULO).astimezone(UTC)
