"""Procura no Asaas quem pagou e ficou sem acesso, e libera.

O aviso automático do Asaas pode não chegar, ser recusado ou falhar na hora de gravar. Esta
rotina não depende dele: compara os pagamentos recebidos com os que já liberaram um plano.
"""

from __future__ import annotations

import logging
import threading
from datetime import date, timedelta
from pathlib import Path

from lotoia.clients.asaas_client import PAID_STATUSES, AsaasClient, AsaasError
from lotoia.clients.asaas_webhook import REFERENCE_PREFIX, release_payment
from lotoia.clients.evolution_client import EvolutionApiClient
from lotoia.clients.local_day import local_today
from lotoia.database.contest_repository import ContestRepository
from lotoia.database.database import (
    DEFAULT_DATABASE_PATH,
    LotoiaClientPayment,
    create_database,
    get_session,
)

logger = logging.getLogger(__name__)

CHECK_SECONDS = 300
LOOKBACK = timedelta(days=7)
# Dia em que a rotina nasceu. Os cadastros foram zerados em 2026-12-30, e um pagamento de
# antes disso liberaria um plano que já foi apagado.
FIRST_DAY = date(2026, 12, 31)


def recover_payments(
    db_path: Path = DEFAULT_DATABASE_PATH,
    *,
    asaas: AsaasClient | None = None,
    evolution_client: EvolutionApiClient | None = None,
    today: date | None = None,
) -> dict[str, int]:
    summary = {"recovered": 0, "failed": 0}
    since = max((today or local_today()) - LOOKBACK, FIRST_DAY)
    paid = {
        str(payment.get("id")): payment
        for payment in (asaas or AsaasClient()).list_payments_since(since)
        if payment.get("status") in PAID_STATUSES
        and str(payment.get("externalReference") or "").lower().startswith(REFERENCE_PREFIX)
    }
    if not paid:
        return summary
    with get_session(db_path) as session:
        released = {
            payment_id
            for (payment_id,) in session.query(LotoiaClientPayment.payment_id).filter(
                LotoiaClientPayment.payment_id.in_(list(paid))
            )
        }
    for payment_id, payment in paid.items():
        if payment_id in released:
            continue
        status = release_payment(payment, db_path=db_path, evolution_client=evolution_client)["status"]
        if status == "ok":
            summary["recovered"] += 1
        elif status == "error":
            summary["failed"] += 1
    if any(summary.values()):
        logger.warning("PAYMENT_RECOVERY %s", summary)
    return summary


def start_payment_recovery(
    stop: threading.Event, *, db_path: Path = DEFAULT_DATABASE_PATH
) -> threading.Thread | None:
    """Liga a busca em segundo plano. Só roda com PostgreSQL e com a chave do Asaas."""
    if ContestRepository(db_path).backend == "sqlite":
        return None
    if not AsaasClient().is_configured:
        logger.error("PAYMENT_RECOVERY_OFF motivo=ASAAS_API_KEY ausente")
        return None

    def _loop() -> None:
        ready = False
        while True:
            try:
                if not ready:
                    create_database(db_path)
                    ready = True
                recover_payments(db_path)
            except AsaasError as exc:
                logger.warning("PAYMENT_RECOVERY_ASAAS_FAILED error=%s", exc)
            except Exception as exc:  # noqa: BLE001 - a rotina não pode parar
                logger.exception("PAYMENT_RECOVERY_ERROR error=%s", exc)
            if stop.wait(CHECK_SECONDS):
                return

    thread = threading.Thread(target=_loop, name="payment-recovery", daemon=True)
    thread.start()
    return thread
