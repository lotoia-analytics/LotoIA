from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import Any

import requests
from sqlalchemy.exc import IntegrityError

from lotoia.clients.constants import PLANS
from lotoia.clients.plan_entitlements import resolve_plan_for_activation
from lotoia.clients.evolution_client import EvolutionApiClient
from lotoia.clients.phone_utils import canonical_brazil_phone
from lotoia.clients.whatsapp_service import activate_client
from lotoia.database.database import (
    DEFAULT_DATABASE_PATH,
    LotoiaClientPayment,
    create_database,
    get_session,
)

logger = logging.getLogger(__name__)

ACTIVATION_EVENTS = frozenset({"PAYMENT_RECEIVED", "PAYMENT_CONFIRMED"})
EXTERNAL_REF_PATTERN = re.compile(r"^lotoia:([a-z]+):(55\d+)$", re.IGNORECASE)


def parse_external_reference(value: str) -> tuple[str, str] | None:
    match = EXTERNAL_REF_PATTERN.match(str(value or "").strip())
    if not match:
        return None
    plan = match.group(1).lower()
    phone = canonical_brazil_phone(match.group(2))
    return plan, phone


def is_valid_webhook_token(received: str, expected: str) -> bool:
    expected_token = str(expected or "").strip()
    if not expected_token:
        return True
    return str(received or "").strip() == expected_token


def build_activation_message(*, plan: str, name: str = "") -> str:
    greeting = f"Olá, {name}!" if str(name or "").strip() else "Olá!"
    resolved_plan = resolve_plan_for_activation(plan)
    return (
        f"{greeting}\n\n"
        "✅ Pagamento confirmado. Seu plano LotoIA está ativo.\n\n"
        "• Até 30 jogos por dia, de 15 dezenas\n"
        "• Acesso por 30 dias, sem cobrança automática\n\n"
        "Mande olá agora para gerar seus jogos."
        if resolved_plan == "completo"
        else (
            f"{greeting}\n\n"
            f"✅ Pagamento confirmado. Seu plano {resolved_plan} está ativo.\n\n"
            "Mande olá agora para gerar seus jogos."
        )
    )


def _claim_payment(payment_id: str, *, db_path: Path) -> bool:
    """Reserva o pagamento antes de liberar; o Asaas pode mandar o mesmo aviso mais de uma vez."""
    with get_session(db_path) as session:
        session.add(LotoiaClientPayment(payment_id=payment_id))
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            return False
    return True


def _release_payment(payment_id: str, *, db_path: Path) -> None:
    with get_session(db_path) as session:
        session.query(LotoiaClientPayment).filter(LotoiaClientPayment.payment_id == payment_id).delete()
        session.commit()


def _resolve_customer_name(payment: dict[str, Any]) -> str:
    customer_id = str(payment.get("customer") or "").strip()
    if not customer_id:
        return ""

    api_key = str(os.getenv("ASAAS_API_KEY", "") or "").strip()
    if not api_key:
        return ""

    base_url = str(os.getenv("ASAAS_API_URL", "https://api.asaas.com/v3") or "").rstrip("/")
    try:
        response = requests.get(
            f"{base_url}/customers/{customer_id}",
            headers={
                "access_token": api_key,
                "User-Agent": "LotoIA-Webhook/1.0",
            },
            timeout=10,
        )
        if response.ok:
            return str(response.json().get("name") or "").strip()
    except Exception:
        logger.exception("Failed to fetch Asaas customer %s", customer_id)
    return ""


def activate_payment(payment: dict[str, Any], *, db_path: Path = DEFAULT_DATABASE_PATH) -> dict[str, Any]:
    """Libera o plano de um pagamento confirmado, uma vez só, sem enviar mensagem."""
    payment_id = str(payment.get("id") or "").strip()
    external_reference = str(payment.get("externalReference") or "").strip()
    parsed = parse_external_reference(external_reference)
    if not parsed:
        return {
            "status": "ignored",
            "reason": "external_reference_not_lotoia",
            "external_reference": external_reference,
        }

    plan, phone = parsed
    resolved_plan = resolve_plan_for_activation(plan)
    if resolved_plan not in PLANS:
        return {"status": "error", "error_code": "INVALID_PLAN", "plan": plan, "phone": phone}

    create_database(db_path)
    if payment_id and not _claim_payment(payment_id, db_path=db_path):
        return {"status": "ignored", "reason": "duplicate_payment", "payment_id": payment_id}

    customer_name = _resolve_customer_name(payment)
    try:
        activation = activate_client(
            phone=phone,
            plan=resolved_plan,
            valor_pago=float(payment.get("value") or 0),
            name=customer_name,
            db_path=db_path,
        )
    except Exception as exc:
        if payment_id:
            _release_payment(payment_id, db_path=db_path)
        if not isinstance(exc, ValueError):
            raise
        return {
            "status": "error",
            "error_code": "ACTIVATION_FAILED",
            "phone": phone,
            "plan": plan,
            "message": str(exc),
        }
    return {
        "status": "ok",
        "payment_id": payment_id,
        "phone": phone,
        "plan": resolved_plan,
        "activation": activation,
        "welcome_message": build_activation_message(plan=resolved_plan, name=customer_name),
    }


def process_asaas_webhook(
    payload: dict[str, Any],
    *,
    db_path: Path = DEFAULT_DATABASE_PATH,
    evolution_client: EvolutionApiClient | None = None,
) -> dict[str, Any]:
    event = str(payload.get("event") or "").strip()
    if event not in ACTIVATION_EVENTS:
        return {
            "status": "ignored",
            "reason": "event_not_handled",
            "event": event,
        }

    result = {**activate_payment(dict(payload.get("payment") or {}), db_path=db_path), "event": event}
    if result["status"] == "ok":
        client = evolution_client or EvolutionApiClient()
        result["welcome_delivered"] = client.send_text(result["phone"], result.pop("welcome_message"))
    return result
