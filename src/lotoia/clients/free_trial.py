"""Teste grátis de 1 dia pelo WhatsApp: início, saldo, encerramento e convite para assinar.

O teste é uma linha em lotoia_clients com plan="teste". Como o telefone é único nessa
tabela, cada número testa uma vez só; ao pagar, a mesma linha vira o plano completo.
"""

from __future__ import annotations

import logging
import re
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy.exc import IntegrityError

from lotoia.clients.constants import (
    OFFICIAL_LANDING_HOST,
    PLAN_PRICE_LABEL,
    TRIAL_FIRST_DELIVERY,
    TRIAL_GAMES_TOTAL,
    TRIAL_HOURS,
    TRIAL_PLAN_ID,
)
from lotoia.clients.evolution_client import EvolutionApiClient
from lotoia.clients.official_result_sync import get_latest_official_contest, sync_latest_official_results
from lotoia.clients.phone_utils import canonical_brazil_phone
from lotoia.clients.repository import ClientRepository
from lotoia.clients.result_conference_service import build_result_conference_message
from lotoia.database.database import (
    DEFAULT_DATABASE_PATH,
    LotoiaClient,
    LotoiaClientGeneration,
    get_session,
)

logger = logging.getLogger(__name__)

# Sem resultado oficial por tanto tempo, o teste encerra mesmo assim.
RESULT_WAIT_LIMIT = timedelta(days=5)
CLOSE_INTERVAL_SECONDS = 15 * 60

# Frase fechada de propósito: o número do bot também recebe conversas pessoais.
_TRIAL_REQUEST = re.compile(
    r"(?:(?:oi|ol[aá])[,!. ]+)?(?:(?:eu )?quero (?:fazer )?(?:o |um )?)?"
    r"teste(?: gr[aá]tis)?(?: d[ao])? loto ?ia[.! ]*",
    re.IGNORECASE,
)

SUBSCRIBE_LINE = f"Assine por {PLAN_PRICE_LABEL} em https://{OFFICIAL_LANDING_HOST}"
TRIAL_UNAVAILABLE_MESSAGE = (
    "Este número já usou o teste grátis ou já teve um plano da LotoIA.\n\n"
    f"{SUBSCRIBE_LINE}"
)
TRIAL_ENDED_MESSAGE = f"Seu teste grátis da LotoIA terminou.\n\n{SUBSCRIBE_LINE}"
TRIAL_GAMES_USED_MESSAGE = (
    f"Você já recebeu os {TRIAL_GAMES_TOTAL} jogos do teste grátis.\n\n"
    "Digite RESULTADO para conferir um concurso.\n\n"
    f"Quer até 30 jogos por dia? {SUBSCRIBE_LINE}"
)


def is_trial_request(text: str) -> bool:
    normalized = " ".join(str(text or "").replace("*", "").split())
    return _TRIAL_REQUEST.fullmatch(normalized) is not None


def is_trial_client(client: dict[str, Any] | None) -> bool:
    return str((client or {}).get("plan") or "").strip().lower() == TRIAL_PLAN_ID


def is_ended_trial(client: dict[str, Any] | None) -> bool:
    return is_trial_client(client) and str((client or {}).get("status") or "").lower() != "ativo"


def start_trial(phone: str, *, db_path: Path = DEFAULT_DATABASE_PATH) -> dict[str, Any] | None:
    """Cria o teste; devolve None quando o número já é ou já foi cliente."""
    repository = ClientRepository(db_path)
    if repository.get_by_phone(phone):
        return None
    now = datetime.now(UTC)
    with get_session(db_path) as session:
        session.add(
            LotoiaClient(
                phone=canonical_brazil_phone(phone),
                name="",
                plan=TRIAL_PLAN_ID,
                formato_maximo=15,
                valor_pago=0.0,
                data_inicio=now,
                data_expiracao=now + timedelta(hours=TRIAL_HOURS),
                status="ativo",
                channel="whatsapp",
            )
        )
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            return None
    return repository.get_by_phone(phone)


def cancel_trial(client_id: int, *, db_path: Path = DEFAULT_DATABASE_PATH) -> None:
    """Desfaz um teste que falhou antes de entregar jogos, para a pessoa poder tentar de novo."""
    with get_session(db_path) as session:
        has_games = (
            session.query(LotoiaClientGeneration.id)
            .filter(LotoiaClientGeneration.client_id == int(client_id))
            .first()
        )
        if has_games is None:
            session.query(LotoiaClient).filter(
                LotoiaClient.id == int(client_id), LotoiaClient.plan == TRIAL_PLAN_ID
            ).delete()
            session.commit()


def build_trial_welcome(*, games_message: str, contest: int | None) -> str:
    contest_label = f"o concurso {contest}" if contest else "o próximo concurso"
    remaining = TRIAL_GAMES_TOTAL - TRIAL_FIRST_DELIVERY
    return (
        "🎁 *Seu teste grátis da LotoIA começou!*\n"
        f"Aqui estão {TRIAL_FIRST_DELIVERY} jogos para {contest_label}.\n\n"
        f"{games_message}\n\n"
        f"Você ainda pode pedir mais {remaining} jogos. É só mandar a quantidade, por exemplo: {remaining}\n\n"
        f"O teste vale por {TRIAL_HOURS} horas. Se o resultado sair depois disso, ele continua até lá, "
        "e eu mando aqui os seus acertos."
    )


def build_trial_menu(*, saldo: int) -> str:
    if saldo <= 0:
        return TRIAL_GAMES_USED_MESSAGE
    return (
        "👋 Olá! *Teste grátis da LotoIA*\n\n"
        f"Você ainda pode pedir {saldo} jogos de 15 dezenas.\n"
        f"Mande a quantidade, por exemplo: {saldo}\n\n"
        "Digite RESULTADO para conferir um concurso."
    )


def _trial_contests(session: Any, client_id: int) -> list[int]:
    rows = (
        session.query(LotoiaClientGeneration.concurso_alvo)
        .filter(
            LotoiaClientGeneration.client_id == int(client_id),
            LotoiaClientGeneration.concurso_alvo.isnot(None),
        )
        .distinct()
        .all()
    )
    return sorted(int(row[0]) for row in rows)


def _set_status(db_path: Path, client_id: int, *, current: str, new: str) -> bool:
    """Troca atômica: só um processo encerra cada teste, e um plano pago nunca é afetado."""
    with get_session(db_path) as session:
        changed = (
            session.query(LotoiaClient)
            .filter(
                LotoiaClient.id == int(client_id),
                LotoiaClient.plan == TRIAL_PLAN_ID,
                LotoiaClient.status == current,
            )
            .update({"status": new}, synchronize_session=False)
        )
        session.commit()
        return bool(changed)


def close_finished_trials(
    *,
    db_path: Path = DEFAULT_DATABASE_PATH,
    evolution_client: EvolutionApiClient | None = None,
    sync_results: Callable[[Path], Any] = sync_latest_official_results,
    now: datetime | None = None,
) -> dict[str, int]:
    """Encerra os testes vencidos cujo resultado já saiu e envia os acertos com o convite."""
    current = now or datetime.now(UTC)
    with get_session(db_path) as session:
        due = [
            (int(row.id), str(row.phone), row.data_expiracao, _trial_contests(session, int(row.id)))
            for row in session.query(LotoiaClient)
            .filter(
                LotoiaClient.plan == TRIAL_PLAN_ID,
                LotoiaClient.status == "ativo",
                LotoiaClient.data_expiracao <= current,
            )
            .all()
        ]
    summary = {"closed": 0, "waiting_result": 0, "failed": 0}
    if not due:
        return summary

    latest = get_latest_official_contest(db_path) or 0
    if any(contests and contests[-1] > latest for _, _, _, contests in due):
        try:
            sync_results(db_path)
        except Exception as exc:  # noqa: BLE001 - tenta de novo na próxima volta
            logger.warning("TRIAL_SYNC_FAILED error=%s", exc)
        latest = get_latest_official_contest(db_path) or 0

    client = evolution_client or EvolutionApiClient()
    for client_id, phone, expires_at, contests in due:
        expires_utc = expires_at if expires_at.tzinfo else expires_at.replace(tzinfo=UTC)
        available = [contest for contest in contests if contest <= latest]
        if len(available) < len(contests) and current < expires_utc + RESULT_WAIT_LIMIT:
            summary["waiting_result"] += 1
            continue
        if not _set_status(db_path, client_id, current="ativo", new="expirado"):
            continue
        parts = [
            build_result_conference_message(contest_number=contest, client_id=client_id, db_path=db_path)
            for contest in available
        ]
        message = "\n\n".join([*parts, TRIAL_ENDED_MESSAGE])
        if client.send_text(phone, message):
            summary["closed"] += 1
        else:
            _set_status(db_path, client_id, current="expirado", new="ativo")
            summary["failed"] += 1
    logger.info("TRIAL_CLOSE %s", summary)
    return summary


def start_trial_closer(
    stop: threading.Event, *, db_path: Path = DEFAULT_DATABASE_PATH
) -> threading.Thread | None:
    """Verifica os testes vencidos em segundo plano enquanto a API estiver no ar."""
    if not EvolutionApiClient().is_configured:
        return None

    def _loop() -> None:
        while not stop.wait(CLOSE_INTERVAL_SECONDS):
            try:
                close_finished_trials(db_path=db_path)
            except Exception as exc:  # noqa: BLE001 - a rotina não pode parar
                logger.exception("TRIAL_CLOSE_ERROR error=%s", exc)

    thread = threading.Thread(target=_loop, name="trial-closer", daemon=True)
    thread.start()
    return thread
