"""Aviso ao dono quando o WhatsApp do bot cai.

Com o WhatsApp fora do ar, o aviso não pode sair por ele: vai por um bot do Telegram, lido de
OWNER_ALERT_TELEGRAM_TOKEN e OWNER_ALERT_TELEGRAM_CHAT_ID. Sem as duas variáveis, não roda.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import requests

from lotoia.clients.evolution_client import EvolutionApiClient

logger = logging.getLogger(__name__)

CHECK_SECONDS = 60
# Uma reconexão ou uma publicação dura menos que isso e não merece aviso.
GRACE_SECONDS = 180
REMINDER_SECONDS = 12 * 3600
OPEN, UNREACHABLE = "open", "unreachable"
BRASILIA = ZoneInfo("America/Sao_Paulo")


class TelegramAlert:
    def __init__(
        self,
        *,
        token: str | None = None,
        chat_id: str | None = None,
        session: requests.Session | None = None,
    ) -> None:
        self.token = str(token or os.getenv("OWNER_ALERT_TELEGRAM_TOKEN", "") or "").strip()
        self.chat_id = str(chat_id or os.getenv("OWNER_ALERT_TELEGRAM_CHAT_ID", "") or "").strip()
        self.session = session or requests.Session()

    @property
    def is_configured(self) -> bool:
        return bool(self.token and self.chat_id)

    def send(self, text: str, *, silent: bool = False) -> bool:
        try:
            response = self.session.post(
                f"https://api.telegram.org/bot{self.token}/sendMessage",
                json={"chat_id": self.chat_id, "text": text, "disable_notification": silent},
                timeout=10,
            )
        except requests.RequestException as exc:
            # O texto do erro traz o endereço com o token: só o tipo vai para o registro.
            logger.error("OWNER_ALERT_ERROR error=%s", type(exc).__name__)
            return False
        if response.status_code != 200:
            logger.error("OWNER_ALERT_ERROR status=%s", response.status_code)
            return False
        return True


def _down_text(state: str, since: float) -> str:
    clock = datetime.fromtimestamp(since, BRASILIA).strftime("%d/%m às %H:%M")
    if state == UNREACHABLE:
        return (
            f"🔴 O WhatsApp do bot LotoIA está sem resposta desde {clock}.\n\n"
            "O serviço da Evolution não respondeu. Veja no Railway se ele está no ar."
        )
    return (
        f"🔴 O WhatsApp do bot LotoIA caiu em {clock}.\n\n"
        "Ninguém recebe resposta até ele voltar. Abra o painel da Evolution e conecte o "
        "número de novo pelo QR Code."
    )


class ConnectionWatch:
    """Guarda desde quando o WhatsApp está fora e o que já foi avisado."""

    def __init__(
        self, read_state: Callable[[], str], send: Callable[..., bool], *, clock: Callable[[], float] = time.time
    ) -> None:
        self.read_state = read_state
        self.send = send
        self.clock = clock
        self.started = False
        self.down_since: float | None = None
        self.alerted_at: float | None = None

    def check(self) -> None:
        state, now = self.read_state(), self.clock()
        if state == OPEN:
            self._connected()
            return
        if self.down_since is None:
            self.down_since = now
        if now - self.down_since < GRACE_SECONDS:
            return
        if self.alerted_at is not None and now - self.alerted_at < REMINDER_SECONDS:
            return
        # Se o envio falhar, a próxima verificação tenta de novo.
        if self.send(_down_text(state, self.down_since)):
            self.alerted_at = now
            self.started = True

    def _connected(self) -> None:
        if self.alerted_at is not None:
            if not self.send("🟢 O WhatsApp do bot LotoIA voltou. Está conectado de novo."):
                return
        elif not self.started:
            # Depois de cada publicação, sem som: mostra que o aviso está funcionando.
            self.send("🟢 Aviso de queda ligado. O WhatsApp do bot LotoIA está conectado.", silent=True)
        self.started = True
        self.down_since = self.alerted_at = None


def read_connection_state(client: EvolutionApiClient) -> str:
    """Devolve "open" quando conectado; "unreachable" quando a Evolution não responde direito."""
    try:
        response = client.session.get(
            f"{client.base_url}/instance/connectionState/{client.instance}",
            headers={"apikey": client.api_key},
            timeout=client.timeout_seconds,
        )
        if response.status_code == 404:
            return "missing"
        if response.status_code != 200:
            logger.warning("CONNECTION_WATCH status=%s", response.status_code)
            return UNREACHABLE
        body: Any = response.json()
        return str(body["instance"].get("state") or "close")
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError) as exc:
        logger.warning("CONNECTION_WATCH error=%s", type(exc).__name__)
        return UNREACHABLE


def start_connection_watch(stop: threading.Event) -> threading.Thread | None:
    alert, client = TelegramAlert(), EvolutionApiClient()
    if not alert.is_configured or not client.is_configured:
        logger.warning("CONNECTION_WATCH desligado: falta configurar o Telegram ou a Evolution")
        return None
    watch = ConnectionWatch(lambda: read_connection_state(client), alert.send)

    def _loop() -> None:
        while True:
            try:
                watch.check()
            except Exception as exc:  # noqa: BLE001 - a rotina não pode parar
                logger.error("CONNECTION_WATCH_ERROR error=%s", type(exc).__name__)
            if stop.wait(CHECK_SECONDS):
                return

    thread = threading.Thread(target=_loop, name="connection-watch", daemon=True)
    thread.start()
    return thread
