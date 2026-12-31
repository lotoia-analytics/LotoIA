"""Assinatura dentro do WhatsApp: ASSINAR, nome, CPF, PIX copia e cola e PAGUEI.

O CPF vai direto para o Asaas: não é gravado no banco nem escrito nos registros.
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from lotoia.clients.asaas_client import PAID_STATUSES, AsaasClient, AsaasError, PixCharge
from lotoia.clients.constants import (
    BLOCKED_MESSAGE,
    DAILY_LIMIT,
    DEFAULT_PLAN_ID,
    OFFICIAL_LANDING_HOST,
    OFFICIAL_LANDING_URL,
    PLAN_PRICE_LABEL,
    PLANS,
    SUPPORT_WHATSAPP_DISPLAY,
)
from lotoia.clients.cpf_cnpj import is_valid_cpf_cnpj
from lotoia.clients.free_trial import is_trial_request
from lotoia.clients.interactive_menu import is_greeting, is_resultado_request
from lotoia.clients.phone_utils import canonical_brazil_phone
from lotoia.clients.whatsapp_state_repository import WhatsAppStateRepository
from lotoia.database.database import DEFAULT_DATABASE_PATH

logger = logging.getLogger(__name__)

STATE_NAME = "assinar_nome"
STATE_CPF = "assinar_cpf"
STATE_PIX_PREFIX = "assinar_pix:"
# Depois disto a conversa parou: o número também recebe conversas pessoais.
FORM_TTL = timedelta(hours=2)
PIX_TTL = timedelta(days=7)

PRICE = float(PLANS[DEFAULT_PLAN_ID]["price"])
SUBSCRIPTION_DAYS = int(PLANS[DEFAULT_PLAN_ID]["subscription_days"])

_SUBSCRIBE_REQUEST = re.compile(
    r"(?:(?:oi|ol[aá])[,!. ]+)?(?:(?:eu )?(?:quero|gostaria de|vou) )?(?:assinar|renovar)"
    r"(?: (?:o |a |meu )?(?:plano|assinatura))?(?: (?:[ao] |d[ao] )?loto ?ia)?[.! ]*",
    re.IGNORECASE,
)
_PAID_CLAIM = re.compile(r"(?:j[aá] |eu )*(?:paguei|pago|fiz o pix|pix feito)[.! ]*", re.IGNORECASE)
_CANCEL = re.compile(r"(?:cancelar?|desistir|sair|parar)[.! ]*", re.IGNORECASE)
_DOCUMENT = re.compile(r"\d[\d.\-/ ]{9,}\d")
_BRAZIL_PHONE = re.compile(r"55\d{10,11}")

CANCEL_HINT = "Para desistir, responda *CANCELAR*."
CANCELLED_MESSAGE = "Tudo bem, a assinatura foi cancelada e nada foi cobrado.\n\nQuando quiser, responda *ASSINAR*."
NAME_INVALID_MESSAGE = f"Preciso do seu *nome completo*, com sobrenome. Exemplo: Maria da Silva\n\n{CANCEL_HINT}"
CPF_INVALID_MESSAGE = f"Esse CPF ou CNPJ não confere. Mande de novo, só os números.\n\n{CANCEL_HINT}"
SITE_FALLBACK_MESSAGE = f"Assine por {PLAN_PRICE_LABEL} em {OFFICIAL_LANDING_URL}"
PIX_FAILED_MESSAGE = (
    "⚠️ Não consegui gerar o PIX agora, e nada foi cobrado.\n\n"
    "Espere alguns minutos e mande o seu *CPF* de novo. "
    f"Se preferir, assine em {OFFICIAL_LANDING_HOST}."
)
CHECK_FAILED_MESSAGE = "⚠️ Não consegui consultar o pagamento agora. Responda *PAGUEI* de novo em alguns minutos."
ACTIVATION_FAILED_MESSAGE = (
    "✅ Recebi o seu pagamento, mas tive um problema ao liberar o plano.\n\n"
    "Vou tentar de novo sozinha e aviso aqui. Se demorar mais de uma hora, fale com o suporte: "
    f"{SUPPORT_WHATSAPP_DISPLAY}."
)
NOT_PAID_YET_MESSAGE = (
    "Ainda não recebi a confirmação do seu PIX. Costuma levar menos de um minuto depois do pagamento.\n\n"
    "Responda *PAGUEI* de novo daqui a pouco. Para receber o código outra vez, responda *ASSINAR*."
)
ALREADY_ACTIVE_MESSAGE = "✅ Esse pagamento já foi confirmado e o seu plano foi liberado.\n\nMande *olá* para pedir seus jogos."
FOREIGN_PHONE_MESSAGE = f"Por aqui só consigo assinar números do Brasil. Fale com o suporte: {SUPPORT_WHATSAPP_DISPLAY}."


def _normalize(text: str) -> str:
    return " ".join(str(text or "").replace("*", "").split())


def is_subscribe_request(text: str) -> bool:
    return _SUBSCRIBE_REQUEST.fullmatch(_normalize(text)) is not None


def _starts_for_stranger(text: str) -> bool:
    """De quem nunca falou com o bot, só vale ASSINAR sozinho ou uma frase que cite a LotoIA."""
    normalized = _normalize(text).lower().rstrip(".! ")
    return normalized == "assinar" or re.search(r"loto ?ia", normalized) is not None


def _split_name_and_document(text: str) -> tuple[str, str]:
    """Aceita também o nome e o CPF na mesma mensagem."""
    match = _DOCUMENT.search(text)
    if not match:
        return text, ""
    name = re.sub(r"\b(?:cpf|cnpj)\b[: ]*", " ", text[: match.start()] + " " + text[match.end() :], flags=re.IGNORECASE)
    return " ".join(name.split()).strip(" ,;:-"), re.sub(r"\D", "", match.group())


def _is_valid_name(name: str) -> bool:
    words = [word for word in name.split() if len(re.findall(r"[^\W\d_]", word)) >= 2]
    return len(words) >= 2 and len(name) <= 80 and "?" not in name and not is_greeting(name)


def _offer(client: dict[str, Any] | None) -> str:
    lines = [
        "📝 *Assinar a LotoIA*",
        "",
        f"{PLAN_PRICE_LABEL}, pago por PIX:",
        f"• Até {DAILY_LIMIT} jogos por dia, de 15 dezenas",
        f"• Acesso por {SUBSCRIPTION_DAYS} dias, sem cobrança automática",
    ]
    is_active = (
        str((client or {}).get("status") or "") == "ativo"
        and str((client or {}).get("plan") or "") == DEFAULT_PLAN_ID
        and int((client or {}).get("dias_restantes") or 0) > 0
    )
    if is_active:
        lines += ["", f"Seu plano está ativo. Os {SUBSCRIPTION_DAYS} dias entram depois dos que você já pagou."]
    return "\n".join(lines)


def _cpf_question() -> str:
    return (
        "Agora me mande o seu *CPF* (ou CNPJ), só os números.\n\n"
        "Ele serve só para gerar a cobrança no Asaas, a empresa que processa o pagamento. "
        f"Privacidade: {OFFICIAL_LANDING_HOST}/privacidade\n\n{CANCEL_HINT}"
    )


def _expiry_line(expires_at: str) -> str:
    try:
        expires = datetime.fromisoformat(expires_at).replace(tzinfo=None)
    except ValueError:
        return ""
    # Com chave PIX cadastrada o código vale meses; só interessa avisar quando vence logo.
    if expires > datetime.now(UTC).replace(tzinfo=None) + timedelta(days=3):
        return ""
    return f"\n\nEste código vale até {expires:%d/%m às %H:%M}."


def _pix_result(phone: str, charge: PixCharge) -> dict[str, Any]:
    price = f"R$ {PRICE:.2f}".replace(".", ",")
    return {
        "status": "ok",
        "phone": phone,
        "message": (
            f"✅ Pronto! O seu PIX é de *{price}*.\n\n"
            "1. Copie o código da próxima mensagem\n"
            "2. No app do seu banco, escolha *PIX Copia e Cola*\n"
            "3. Cole o código e confirme\n\n"
            "Quando o pagamento cair, eu aviso aqui e libero os seus jogos. "
            "Se demorar, responda *PAGUEI*." + _expiry_line(charge.expires_at)
        ),
        # Sozinho na mensagem, para a pessoa copiar com um toque.
        "extra_messages": [charge.copy_paste],
    }


class SubscriptionFlow:
    def __init__(
        self,
        phone: str,
        *,
        client: dict[str, Any] | None,
        db_path: Path = DEFAULT_DATABASE_PATH,
        asaas: AsaasClient | None = None,
    ) -> None:
        self.phone = canonical_brazil_phone(phone)
        self.client = client
        self.db_path = db_path
        self.states = WhatsAppStateRepository(db_path)
        self.asaas = asaas or AsaasClient()

    def handle(self, text: str) -> dict[str, Any] | None:
        """Resposta da assinatura, ou None quando a mensagem é de outro assunto."""
        if is_subscribe_request(text) and (self.client or self._state() or _starts_for_stranger(text)):
            return self._start()
        state = self._state()
        if state.startswith(STATE_PIX_PREFIX):
            if _PAID_CLAIM.fullmatch(_normalize(text)):
                return self._check_payment(state.removeprefix(STATE_PIX_PREFIX))
            return None
        if state not in {STATE_NAME, STATE_CPF}:
            return None
        if not text.strip():
            return {"status": "ignored", "reason": "subscription_without_text", "phone": self.phone}
        if is_resultado_request(text) or is_trial_request(text):
            self._finish()
            return None
        if _CANCEL.fullmatch(_normalize(text)):
            self._finish()
            return self._prompt(CANCELLED_MESSAGE)
        return self._receive_name(text) if state == STATE_NAME else self._receive_document(text)

    def _state(self) -> str:
        saved = self.states.get_state(self.phone)
        state = str(saved.get("state") or "")
        updated_at = saved.get("updated_at")
        if not state.startswith("assinar_") or not isinstance(updated_at, datetime):
            return ""
        updated_at = updated_at if updated_at.tzinfo else updated_at.replace(tzinfo=UTC)
        ttl = PIX_TTL if state.startswith(STATE_PIX_PREFIX) else FORM_TTL
        return state if datetime.now(UTC) - updated_at <= ttl else ""

    def _finish(self) -> None:
        self.states.reset_state(self.phone)

    def _prompt(self, message: str) -> dict[str, Any]:
        return {"status": "prompt", "phone": self.phone, "message": message}

    def _known_name(self) -> str:
        # Fica no banco para resistir a um reinício; qualquer troca de estado o apaga.
        form_name = str(self.states.get_state(self.phone).get("form_name") or "")
        return form_name or str((self.client or {}).get("name") or "").strip()

    def _start(self) -> dict[str, Any]:
        if str((self.client or {}).get("status") or "").lower() == "bloqueado":
            return self._prompt(BLOCKED_MESSAGE)
        if not self.asaas.is_configured:
            logger.error("SUBSCRIPTION_ASAAS_KEY_MISSING")
            return self._prompt(SITE_FALLBACK_MESSAGE)
        if not _BRAZIL_PHONE.fullmatch(self.phone):
            return self._prompt(FOREIGN_PHONE_MESSAGE)
        previous = self._state()
        if previous.startswith(STATE_PIX_PREFIX):
            pending = self._resend_pending(previous.removeprefix(STATE_PIX_PREFIX))
            if pending:
                return pending
        self.states.clear_awaiting_concurso(self.phone)
        if self._known_name():
            self.states.set_state(self.phone, STATE_CPF)
            return self._prompt(f"{_offer(self.client)}\n\n{_cpf_question()}")
        self.states.set_state(self.phone, STATE_NAME)
        return self._prompt(f"{_offer(self.client)}\n\nPara começar, qual é o seu *nome completo*?\n\n{CANCEL_HINT}")

    def _resend_pending(self, payment_id: str) -> dict[str, Any] | None:
        """O PIX ainda em aberto é reenviado, para a pessoa não ficar com duas cobranças."""
        try:
            payment = self.asaas.get_payment(payment_id)
            if payment.get("status") in PAID_STATUSES:
                activated = self._activate(payment)
                return activated if activated["message"] != ALREADY_ACTIVE_MESSAGE else None
            if payment.get("status") == "PENDING" and float(payment.get("value") or 0) == PRICE:
                return _pix_result(self.phone, self.asaas.get_pix(payment_id))
        except AsaasError as exc:
            logger.warning("SUBSCRIPTION_RESEND_FAILED error=%s", exc)
        return None

    def _receive_name(self, text: str) -> dict[str, Any]:
        name, document = _split_name_and_document(_normalize(text))
        if not _is_valid_name(name):
            return self._prompt(NAME_INVALID_MESSAGE)
        self.states.set_state(self.phone, STATE_CPF, form_name=name)
        if document:
            return self._receive_document(document)
        return self._prompt(f"Obrigado, {name.split()[0]}!\n\n{_cpf_question()}")

    def _receive_document(self, text: str) -> dict[str, Any]:
        document = re.sub(r"\D", "", text)
        if not is_valid_cpf_cnpj(document):
            return self._prompt(CPF_INVALID_MESSAGE)
        name = self._known_name()
        if not name:
            self.states.set_state(self.phone, STATE_NAME)
            return self._prompt(f"Só mais uma vez: qual é o seu *nome completo*?\n\n{CANCEL_HINT}")
        # Sai do formulário antes da cobrança: uma mensagem repetida não gera um segundo PIX.
        self.states.reset_state(self.phone)
        try:
            charge = self.asaas.create_pix_charge(
                name=name, cpf_cnpj=document, phone=self.phone, plan=DEFAULT_PLAN_ID, value=PRICE
            )
        except (AsaasError, KeyError) as exc:
            logger.error("SUBSCRIPTION_PIX_FAILED error=%s", exc)
            self.states.set_state(self.phone, STATE_CPF, form_name=name)
            return self._prompt(PIX_FAILED_MESSAGE)
        self.states.set_state(self.phone, f"{STATE_PIX_PREFIX}{charge.payment_id}")
        return _pix_result(self.phone, charge)

    def _check_payment(self, payment_id: str) -> dict[str, Any]:
        try:
            payment = self.asaas.get_payment(payment_id)
        except AsaasError as exc:
            logger.warning("SUBSCRIPTION_CHECK_FAILED error=%s", exc)
            return self._prompt(CHECK_FAILED_MESSAGE)
        if payment.get("status") not in PAID_STATUSES:
            return self._prompt(NOT_PAID_YET_MESSAGE)
        return self._activate(payment)

    def _activate(self, payment: dict[str, Any]) -> dict[str, Any]:
        """Libera mesmo que o aviso automático do Asaas não tenha chegado."""
        # Import tardio: asaas_webhook depende de whatsapp_service, que usa este módulo.
        from lotoia.clients.asaas_webhook import activate_payment, report_to_owner

        result = activate_payment(payment, db_path=self.db_path)
        report_to_owner(result)
        if result["status"] == "ok":
            return self._prompt(str(result["welcome_message"]))
        if result.get("reason") == "duplicate_payment":
            return self._prompt(ALREADY_ACTIVE_MESSAGE)
        logger.error("SUBSCRIPTION_ACTIVATION_FAILED code=%s", result.get("error_code") or result.get("reason"))
        return self._prompt(ACTIVATION_FAILED_MESSAGE)
