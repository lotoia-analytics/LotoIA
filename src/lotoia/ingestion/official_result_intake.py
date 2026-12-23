"""Recebe o resultado oficial buscado na Caixa por um computador no Brasil.

A Caixa responde 403 aos nossos servidores. O programa em scripts/windows/instalar_busca_caixa.ps1
roda no computador do operador, consulta a Caixa e entrega a resposta aqui.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from lotoia.clients.draw_schedule import scheduled_draw
from lotoia.database.contest_repository import ContestRepository
from lotoia.ingestion.caixa_api_client import DEFAULT_CAIXA_LOTOFACIL_URL, CaixaApiClient

logger = logging.getLogger(__name__)

SAO_PAULO = ZoneInfo("America/Sao_Paulo")
# SHA-256 da chave aleatória criada no computador. O repositório é público: aqui fica só o resumo,
# do qual não dá para voltar à chave. Para trocar de computador, troque o valor.
INTAKE_KEY_SHA256 = "f6e0690e30cd9d14112bb2f0220052abf5c1d2237515fab552577d8ef3fef2cf"
# Os valores dos prêmios saem pouco depois das dezenas; depois disto não vale mais insistir.
PRIZE_WAIT_DAYS = 2


class IntakeRejected(ValueError):
    """O resultado recebido não pode ser gravado."""


def is_valid_intake_key(key: str, expected_sha256: str | None = None) -> bool:
    expected = (INTAKE_KEY_SHA256 if expected_sha256 is None else expected_sha256).strip().lower()
    received = hashlib.sha256(key.strip().encode("utf-8")).hexdigest()
    return len(expected) == 64 and hmac.compare_digest(received, expected)


def _parse_date(value: object) -> date | None:
    try:
        return datetime.strptime(str(value or "").strip(), "%d/%m/%Y").date()
    except ValueError:
        return None


def _has_prizes(metadata: object) -> bool:
    if isinstance(metadata, str):
        try:
            metadata = json.loads(metadata)
        except ValueError:
            return False
    tiers = metadata.get("listaRateioPremio") if isinstance(metadata, dict) else None
    try:
        return any(float(tier.get("valorPremio") or 0) > 0 for tier in tiers or [])
    except (AttributeError, TypeError, ValueError):
        return False


def next_wanted_contest(repository: ContestRepository, now: datetime | None = None) -> int | None:
    """Concurso que falta buscar agora; None quando não há nada a fazer."""
    current = (now or datetime.now(SAO_PAULO)).astimezone(SAO_PAULO)
    latest = repository.get_latest_contest_record()
    drawn_on = _parse_date((latest or {}).get("data"))
    if latest is None or drawn_on is None:
        return None
    number = int(latest["concurso"])
    today = current.date()
    if not _has_prizes(latest.get("metadata_json")) and today - drawn_on <= timedelta(days=PRIZE_WAIT_DAYS):
        return number
    day = drawn_on + timedelta(days=1)
    while day <= today:
        draw = scheduled_draw(day)
        if draw is not None and draw <= current:
            return number + 1
        day += timedelta(days=1)
    return None


def save_official_result(
    repository: ContestRepository, payload: dict[str, Any], now: datetime | None = None
) -> dict[str, Any]:
    """Grava a resposta da Caixa. Nunca troca as dezenas de um concurso já gravado."""
    today = (now or datetime.now(SAO_PAULO)).astimezone(SAO_PAULO).date()
    try:
        result = CaixaApiClient._normalize(payload, DEFAULT_CAIXA_LOTOFACIL_URL)
    except (TypeError, ValueError) as exc:
        raise IntakeRejected(f"Resposta da Caixa inválida: {exc}") from exc
    if str(payload.get("tipoJogo") or "").upper() != "LOTOFACIL":
        raise IntakeRejected("O resultado não é da Lotofácil.")

    latest = repository.get_latest_contest_record()
    if latest is None:
        raise IntakeRejected("O banco ainda não tem concursos.")
    last_number = int(latest["concurso"])
    if result.contest_number not in (last_number, last_number + 1):
        raise IntakeRejected(f"Esperado o concurso {last_number} ou {last_number + 1}.")

    drawn_on = _parse_date(result.draw_date)
    if drawn_on is None or drawn_on > today:
        raise IntakeRejected("Data do sorteio inválida.")

    if result.contest_number == last_number:
        if sorted(int(number) for number in latest["dezenas"]) != result.numbers:
            logger.error("RESULT_INTAKE_CONFLICT contest=%s", last_number)
            raise IntakeRejected(f"As dezenas do concurso {last_number} são diferentes das gravadas.")
        if _has_prizes(latest.get("metadata_json")) or not _has_prizes(payload):
            return {"contest": last_number, "saved": False}
    else:
        last_date = _parse_date(latest.get("data"))
        if last_date is not None and drawn_on <= last_date:
            raise IntakeRejected("A data do sorteio não é posterior à do concurso anterior.")

    with repository.transaction() as session:
        repository.save_contest(result.to_contest_record(), commit=False, session=session)
    if not repository.confirm_sync_persistence(result.contest_number).get("ok"):
        raise RuntimeError(f"O concurso {result.contest_number} não foi confirmado no banco.")
    logger.info("RESULT_INTAKE_SAVED contest=%s", result.contest_number)
    return {"contest": result.contest_number, "saved": True}
