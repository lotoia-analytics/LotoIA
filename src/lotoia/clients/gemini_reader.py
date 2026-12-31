"""Usa o Gemini só para entender a pergunta do dono; quem calcula é a LotoIA.

Vai para o Google apenas o texto que o dono escreveu, sem telefone e sem números longos
(CPF, celular). No plano grátis o Google pode usar esse texto para melhorar os produtos dele.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from typing import Any

import requests

from lotoia.statistics.contest_queries import QUERY_LABELS

logger = logging.getLogger(__name__)

API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
MAX_TEXT = 500

QUERIES = (
    "frequencia",
    "atraso",
    "dezenas",
    "gerar_jogos",
    "resultado",
    "ciclo",
    "padrao",
    "analisar_cartao",
    "ja_saiu",
    "proximo_concurso",
    "ajuda",
)
NOT_SAID = "nao_informada"
BASES = ("mais_saem", "menos_saem", "mais_atrasadas", "padrao_lotoia")

_NUMBERS = {"type": "array", "items": {"type": "integer"}}
SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "consulta": {"type": "string", "enum": list(QUERIES)},
        "ordem": {"type": "string", "enum": ["mais", "menos", NOT_SAID]},
        "concursos": {"type": "integer"},
        "quantidade": {"type": "integer"},
        "base": {"type": "string", "enum": [*BASES, NOT_SAID]},
        "dezenas": _NUMBERS,
        "excluir": _NUMBERS,
        "tamanho": {"type": "integer"},
        "concurso": {"type": "integer"},
        "padrao": {"type": "string", "enum": list(QUERY_LABELS)},
    },
    # Obrigatórios para uma omissão do Gemini não virar, calada, um valor padrão.
    "required": ["consulta", "ordem", "base", "concursos", "quantidade"],
}

INSTRUCTION = f"""Você classifica perguntas sobre a Lotofácil da Caixa (dezenas de 1 a 25, 15 sorteadas).
Responda só com o JSON. Nunca calcule nem invente resultados. Não suponha o que a pessoa não disse.

consulta:
- frequencia: ranking das dezenas que mais ou menos saíram.
- atraso: dezenas há mais concursos sem sair.
- dezenas: quantas vezes saíram dezenas específicas; coloque-as em "dezenas".
- gerar_jogos: montar jogos ou cartões.
- resultado: dezenas sorteadas em um concurso.
- ciclo: ciclo das dezenas, quais faltam para fechar.
- padrao: com que frequência sai cada valor de um padrão; escolha em "padrao".
- analisar_cartao: avaliar um cartão de 15 dezenas ou mais que a pessoa mandou.
- ja_saiu: se um jogo inteiro, ou as 15 dezenas de um concurso, já tinha sido sorteado igual antes, ou
  quantas vezes; vale também para "esse jogo" e "essas dezenas", ditos da resposta anterior do bot.
- proximo_concurso: número, dia ou hora do próximo sorteio.
- ajuda: qualquer outro assunto, conversa, outra loteria (Mega-Sena, Lotofácil Turbo) ou pedido confuso.

Campos:
- ordem, em frequencia: "mais" ou "menos"; nas outras consultas, "{NOT_SAID}".
- concursos: quantos concursos recentes olhar; 0 se a pessoa não disse.
- quantidade: quantas dezenas listar ou quantos jogos montar; 0 se a pessoa não disse.
- base, em gerar_jogos: "mais_saem" (mais saem, mais sorteadas, quentes), "menos_saem" (menos saem, frias),
  "mais_atrasadas", ou "padrao_lotoia" só se a pessoa pedir o padrão da LotoIA. Se ela não disser no que
  se basear, e nas outras consultas, "{NOT_SAID}".
- dezenas: em gerar_jogos, as dezenas fixas. excluir: as que não podem entrar.
- tamanho: dezenas por jogo, se a pessoa disse.
- concurso: número do concurso em resultado ou ja_saiu. Omita para o último ou se a pessoa não disse.
- padrao: {"; ".join(f"{key} = {label}" for key, label in QUERY_LABELS.items())}.

Se vier uma pergunta anterior, use-a só para completar a atual ("e nos últimos 50?").

Exemplo: "faça um jogo de 15 dezenas baseado nos números que mais saem" é gerar_jogos com base mais_saem,
quantidade 1, tamanho 15, concursos 0 e ordem {NOT_SAID}."""


class GeminiError(RuntimeError):
    """O Gemini não respondeu; a mensagem vai para o dono."""


NO_KEY_MESSAGE = (
    "As consultas ainda não estão ligadas: falta a chave GEMINI_API_KEY no serviço "
    "intuitive-gratitude do Railway."
)
LIMIT_MESSAGE = "O limite grátis do Gemini acabou por agora. Tente de novo em alguns minutos; se continuar, amanhã."
KEY_REFUSED_MESSAGE = "O Gemini recusou o pedido. Confira a chave GEMINI_API_KEY no Railway."
UNAVAILABLE_MESSAGE = "Não consegui falar com o Gemini agora. Tente de novo em instantes."

_LONG_NUMBER = re.compile(r"\+?\d{6,}|\d{3}\.\d{3}\.\d{3}[-\s]?\d{2}|\(?\d{2}\)?\s?9?\d{4}[-\s]\d{4}\b")


def safe_text(text: str) -> str:
    """Tira CPF, celular e outros números longos antes de o texto sair daqui."""
    return _LONG_NUMBER.sub("#", " ".join(str(text or "").split()))[:MAX_TEXT]


def read_question(text: str, *, previous: str = "", session: Any = requests) -> dict[str, Any]:
    """Devolve o pedido em campos. Os valores ainda precisam ser conferidos por quem usa."""
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        raise GeminiError(NO_KEY_MESSAGE)
    prompt = f"Pergunta: {safe_text(text)}"
    if previous:
        prompt = f"Pergunta anterior: {safe_text(previous)}\n{prompt}"
    body = {
        "systemInstruction": {"parts": [{"text": INSTRUCTION}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseJsonSchema": SCHEMA,
        },
    }
    url = API_URL.format(model=os.getenv("GEMINI_MODEL", "").strip() or DEFAULT_MODEL)
    for attempt in range(2):
        try:
            response = session.post(url, json=body, headers={"x-goog-api-key": key}, timeout=15)
        except requests.RequestException as exc:
            logger.warning("GEMINI_UNREACHABLE error=%s", type(exc).__name__)
            raise GeminiError(UNAVAILABLE_MESSAGE) from exc
        if response.status_code < 500 or attempt:
            break
        time.sleep(1)
    if response.status_code != 200:
        logger.warning("GEMINI_REFUSED status=%s body=%s", response.status_code, response.text[:300])
        if response.status_code == 429:
            raise GeminiError(LIMIT_MESSAGE)
        raise GeminiError(KEY_REFUSED_MESSAGE if response.status_code < 500 else UNAVAILABLE_MESSAGE)
    try:
        parts = response.json()["candidates"][0]["content"]["parts"]
        found = json.loads("".join(part.get("text", "") for part in parts if not part.get("thought")))
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        logger.warning("GEMINI_BAD_ANSWER error=%s", type(exc).__name__)
        raise GeminiError(UNAVAILABLE_MESSAGE) from exc
    return found if isinstance(found, dict) else {}
