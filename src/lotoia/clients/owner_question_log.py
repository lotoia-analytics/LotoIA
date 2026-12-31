"""Guarda as perguntas do dono ao bot e as respostas, para conferir os acertos depois.

Só é chamado para o número do dono. Comandos, assinatura e mensagens de clientes não passam por aqui.
"""

from __future__ import annotations

import logging
from pathlib import Path

from sqlalchemy.schema import CreateTable

from lotoia.clients.gemini_reader import safe_text
from lotoia.database.database import OwnerQuestion, get_engine, get_session

logger = logging.getLogger(__name__)


def save_owner_question(question: str, answer: str, *, db_path: Path) -> None:
    """Nunca levanta erro: a resposta chega mesmo se a gravação falhar."""
    try:
        with get_engine(db_path).begin() as connection:
            connection.execute(CreateTable(OwnerQuestion.__table__, if_not_exists=True))
        with get_session(db_path) as session:
            session.add(OwnerQuestion(question=safe_text(question), answer=answer))
            session.commit()
    except Exception as exc:  # noqa: BLE001 - fronteira do WhatsApp
        logger.error("OWNER_QUESTION_SAVE_ERROR error=%s", type(exc).__name__)
