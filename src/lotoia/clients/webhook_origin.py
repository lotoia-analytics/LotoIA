"""Senha combinada entre a Evolution e o bot no webhook do WhatsApp.

O próprio bot grava a senha no cabeçalho do webhook da Evolution e só passa a exigi-la
depois de reler o webhook e ver a senha gravada. Assim ele nunca cobra uma senha que a
Evolution ainda não envia.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import threading
from typing import Any

import requests

logger = logging.getLogger(__name__)

TOKEN_HEADER = "x-lotoia-webhook-token"
WEBHOOK_PATH = "/whatsapp/webhook"
MESSAGE_EVENT = "MESSAGES_UPSERT"
RETRY_SECONDS = 30
RECHECK_SECONDS = 600
TIMEOUT_SECONDS = 10


def _webhook_token(api_key: str) -> str:
    """A senha sai da chave da Evolution: não há variável nova para cadastrar nem para vazar."""
    return hmac.new(api_key.encode(), b"lotoia-whatsapp-webhook", hashlib.sha256).hexdigest()


class WebhookOrigin:
    """Mantém a senha gravada na Evolution e diz se uma chamada ao webhook veio dela."""

    def __init__(self, *, base_url: str, api_key: str, instance: str, session: Any = None) -> None:
        self.base_url = base_url.strip().rstrip("/")
        self.api_key = api_key.strip()
        self.instance = instance.strip()
        self.session = session or requests.Session()
        self.confirmed = False

    @classmethod
    def from_env(cls) -> WebhookOrigin:
        return cls(
            base_url=os.getenv("EVOLUTION_API_URL", ""),
            api_key=os.getenv("EVOLUTION_API_KEY", ""),
            instance=os.getenv("EVOLUTION_INSTANCE_NAME", ""),
        )

    @property
    def is_configured(self) -> bool:
        return bool(self.base_url and self.api_key and self.instance)

    def accepts(self, received_token: str | None) -> bool:
        if not self.confirmed:
            return True
        expected = _webhook_token(self.api_key)
        return hmac.compare_digest(str(received_token or "").strip().encode(), expected.encode())

    def sync(self) -> bool:
        """Grava a senha na Evolution, se faltar. Depois de confirmada, a exigência não volta atrás."""
        webhook = self._find()
        problem = _webhook_problem(webhook)
        if problem:
            logger.error("WEBHOOK_ORIGIN: senha não gravada na Evolution: %s", problem)
            return False
        if not self._has_token(webhook):
            self._save(webhook)
            webhook = self._find()
        if _webhook_problem(webhook) or not self._has_token(webhook):
            logger.error("WEBHOOK_ORIGIN: a Evolution não guardou a senha do webhook")
            return False
        if not self.confirmed:
            logger.info("WEBHOOK_ORIGIN: senha confirmada na Evolution; o webhook passa a exigi-la")
        self.confirmed = True
        return True

    def _has_token(self, webhook: dict[str, Any]) -> bool:
        return (webhook.get("headers") or {}).get(TOKEN_HEADER) == _webhook_token(self.api_key)

    def _find(self) -> dict[str, Any]:
        response = self.session.get(
            f"{self.base_url}/webhook/find/{self.instance}",
            headers={"apikey": self.api_key},
            timeout=TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        data = response.json()
        return data if isinstance(data, dict) else {}

    def _save(self, webhook: dict[str, Any]) -> None:
        """Regrava o webhook como estava, só com a senha a mais."""
        response = self.session.post(
            f"{self.base_url}/webhook/set/{self.instance}",
            json={
                "webhook": {
                    "enabled": True,
                    "url": webhook["url"],
                    "events": webhook["events"],
                    "byEvents": bool(webhook.get("webhookByEvents")),
                    "base64": bool(webhook.get("webhookBase64")),
                    "headers": {
                        **(webhook.get("headers") or {}),
                        TOKEN_HEADER: _webhook_token(self.api_key),
                    },
                }
            },
            headers={"apikey": self.api_key},
            timeout=TIMEOUT_SECONDS,
        )
        response.raise_for_status()


def _webhook_problem(webhook: dict[str, Any]) -> str:
    """Só mexe no webhook da instância que de fato entrega as mensagens a este bot."""
    if not webhook.get("enabled"):
        return "a instância não tem webhook próprio ligado"
    if not str(webhook.get("url") or "").rstrip("/").endswith(WEBHOOK_PATH):
        return "o webhook da instância aponta para outro endereço"
    if MESSAGE_EVENT not in (webhook.get("events") or []):
        return f"o webhook da instância não envia {MESSAGE_EVENT}"
    return ""


def start_webhook_origin(stop: threading.Event, origin: WebhookOrigin) -> threading.Thread | None:
    """Confere a senha ao ligar e de tempos em tempos, para o caso de a instância ser recriada."""
    if not origin.is_configured:
        return None

    def _loop() -> None:
        while True:
            try:
                synced = origin.sync()
            except Exception as exc:  # noqa: BLE001 - a rotina não pode parar
                # Só o tipo: a mensagem do erro pode trazer o endereço da Evolution.
                logger.error("WEBHOOK_ORIGIN: falha ao falar com a Evolution (%s)", type(exc).__name__)
                synced = False
            if stop.wait(RECHECK_SECONDS if synced else RETRY_SECONDS):
                return

    thread = threading.Thread(target=_loop, name="webhook-origin", daemon=True)
    thread.start()
    return thread
