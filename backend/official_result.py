from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from lotoia.database.contest_repository import ContestRepository
from lotoia.database.database import DEFAULT_DATABASE_PATH
from lotoia.ingestion.official_result_intake import (
    IntakeRejected,
    is_valid_intake_key,
    next_wanted_contest,
    save_official_result,
)

MAX_BODY_BYTES = 64 * 1024


def _require_key(x_lotoia_key: str = Header(default="")) -> None:
    if not is_valid_intake_key(x_lotoia_key):
        raise HTTPException(status_code=401, detail="Chave inválida.")


router = APIRouter(prefix="/internal/resultado-oficial", tags=["resultado"], dependencies=[Depends(_require_key)])


def _save(payload: dict[str, Any]) -> dict[str, Any]:
    return save_official_result(ContestRepository(DEFAULT_DATABASE_PATH), payload)


@router.get("")
def wanted_contest() -> dict[str, int]:
    """Concurso que falta buscar na Caixa; 0 quando não falta nenhum."""
    return {"concurso": next_wanted_contest(ContestRepository(DEFAULT_DATABASE_PATH)) or 0}


@router.post("")
async def receive_result(request: Request) -> dict[str, Any]:
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY_BYTES:
            raise HTTPException(status_code=413, detail="Resposta grande demais.")
    try:
        payload = json.loads(body)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="JSON inválido.") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail="JSON inválido.")
    try:
        return await run_in_threadpool(_save, payload)
    except IntakeRejected as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
