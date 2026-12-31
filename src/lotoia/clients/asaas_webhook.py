from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import Any

import requests

from lotoia.clients.constants import OWNER_WHATSAPP
from lotoia.clients.plan_entitlements import resolve_plan_for_activation
from lotoia.clients.evolution_client import EvolutionApiClient
from lotoia.clients.phone_utils import canonical_brazil_phone
from lotoia.clients.repository import DuplicatePaymentError
from lotoia.clients.whatsapp_service import activate_client
from lotoia.database.database import DEFAULT_DATABASE_PATH
from lotoia.statistics.prize_value import format_brl

logger = logging.getLogger(__name__)

ACTIVATION_EVENTS = frozenset({"PAYMENT_RECEIVED", "PAYMENT_CONFIRMED"})
REFERENCE_PREFIX = "lotoia:"
# Pagamentos com problema que o dono já sabe; vale até o serviço reiniciar.
_reported: set[str] = set()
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
    """Libera o plano de um pagamento confirmado, uma vez só, sem enviar mensagem ao cliente.

    Nunca levanta erro: `retry` diz se tentar de novo pode resolver.
    """
    payment_id = str(payment.get("id") or "").strip()
    external_reference = str(payment.get("externalReference") or "").strip()
    if not external_reference.lower().startswith(REFERENCE_PREFIX):
        return {
            "status": "ignored",
            "reason": "external_reference_not_lotoia",
            "external_reference": external_reference,
        }

    found = {"payment_id": payment_id, "value": payment.get("value")}
    parsed = parse_external_reference(external_reference)
    if not parsed:
        logger.error("PAYMENT_BAD_REFERENCE payment=%s", payment_id)
        return {**found, "status": "error", "error_code": "INVALID_REFERENCE", "phone": "", "retry": False}

    plan, phone = parsed
    found["phone"] = phone
    try:
        resolved_plan = resolve_plan_for_activation(plan)
    except ValueError:
        logger.error("PAYMENT_BAD_PLAN payment=%s plan=%s", payment_id, plan)
        return {**found, "status": "error", "error_code": "INVALID_PLAN", "plan": plan, "retry": False}

    customer_name = _resolve_customer_name(payment)
    try:
        activation = activate_client(
            phone=phone,
            plan=resolved_plan,
            valor_pago=float(payment.get("value") or 0),
            name=customer_name,
            payment_id=payment_id,
            db_path=db_path,
        )
    except DuplicatePaymentError:
        return {**found, "status": "ignored", "reason": "duplicate_payment"}
    except Exception:  # noqa: BLE001 - quem pagou não pode ficar sem acesso em silêncio
        logger.exception("PAYMENT_ACTIVATION_FAILED payment=%s", payment_id)
        return {**found, "status": "error", "error_code": "ACTIVATION_FAILED", "plan": plan, "retry": True}
    return {
        **found,
        "status": "ok",
        "plan": resolved_plan,
        "activation": activation,
        "welcome_message": build_activation_message(plan=resolved_plan, name=customer_name),
    }


def _describe(result: dict[str, Any]) -> str:
    return (
        f"Cliente: {result.get('phone') or 'número não identificado'}\n"
        f"Valor: {format_brl(float(result.get('value') or 0))}\n"
        f"Pagamento no Asaas: {result.get('payment_id')}"
    )


def report_to_owner(result: dict[str, Any], *, evolution_client: EvolutionApiClient | None = None) -> None:
    """Avisa o dono, uma vez por pagamento, quando alguém pagou e ficou sem acesso ou sem aviso."""
    payment_id = str(result.get("payment_id") or "")
    if result["status"] == "error":
        if payment_id in _reported:
            return
        next_step = (
            "Vou tentar de novo sozinha e aviso aqui quando liberar."
            if result["retry"]
            else "Tentar de novo não resolve: confira o pagamento no Asaas e fale com o cliente."
        )
        text = f"⚠️ *Pagamento sem acesso liberado*\n\n{_describe(result)}\n\n{next_step}"
    elif result.get("welcome_delivered") is False:
        text = (
            f"⚠️ *Plano liberado, mas o cliente não recebeu o aviso*\n\n{_describe(result)}\n\n"
            "O número pode estar errado ou sem WhatsApp. Fale com o cliente."
        )
    elif payment_id in _reported and (result["status"] == "ok" or result.get("reason") == "duplicate_payment"):
        text = f"✅ *Resolvido: o acesso foi liberado*\n\n{_describe(result)}"
    else:
        return

    delivered = (evolution_client or EvolutionApiClient()).send_text(OWNER_WHATSAPP, text)
    if not delivered:
        logger.error("PAYMENT_OWNER_ALERT_FAILED payment=%s", payment_id)
    elif result["status"] == "error":
        _reported.add(payment_id)
    else:
        _reported.discard(payment_id)


def release_payment(
    payment: dict[str, Any],
    *,
    db_path: Path = DEFAULT_DATABASE_PATH,
    evolution_client: EvolutionApiClient | None = None,
) -> dict[str, Any]:
    """Libera o plano, avisa o cliente e, se algo falhar, o dono."""
    client = evolution_client or EvolutionApiClient()
    result = activate_payment(payment, db_path=db_path)
    if result["status"] == "ok":
        result["welcome_delivered"] = client.send_text(result["phone"], result.pop("welcome_message"))
    report_to_owner(result, evolution_client=client)
    return result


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
    payment = dict(payload.get("payment") or {})
    return {**release_payment(payment, db_path=db_path, evolution_client=evolution_client), "event": event}
