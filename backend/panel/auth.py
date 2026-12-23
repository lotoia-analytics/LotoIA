"""Login do painel: sessão gravada no banco, cookie só do servidor."""

from __future__ import annotations

import os
import threading
import time
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ValidationError

from lotoia.authentication import AuthenticationService, LoginRequest
from lotoia.database.database import (
    DEFAULT_DATABASE_PATH,
    AuthSession,
    InstitutionalUser,
    get_session,
)
from lotoia.governance.cloud_runtime_policy import is_cloud_production_runtime

COOKIE = "lotoia_painel"
ORIGIN = "painel_novo"
ROLE = "admin"
SESSION_LIFE = timedelta(days=30)
FAILURE_WINDOW_SECONDS = 15 * 60
MAX_FAILURES_PER_CLIENT, MAX_FAILURES = 5, 60

router = APIRouter(prefix="/api")


class LoginGuard:
    """Trava o login depois de várias senhas erradas.

    O limite por endereço impede que um estranho tranque o dono do painel do lado
    de fora; o limite geral segura quem troca de endereço.
    """

    def __init__(self) -> None:
        self._failures: list[tuple[float, str]] = []
        self._lock = threading.Lock()

    def blocked(self, client: str) -> bool:
        limit = time.monotonic() - FAILURE_WINDOW_SECONDS
        with self._lock:
            self._failures = [item for item in self._failures if item[0] > limit]
            own = sum(address == client for _, address in self._failures)
            return own >= MAX_FAILURES_PER_CLIENT or len(self._failures) >= MAX_FAILURES

    def failed(self, client: str) -> None:
        with self._lock:
            self._failures.append((time.monotonic(), client))

    def reset(self, client: str) -> None:
        with self._lock:
            self._failures = [item for item in self._failures if item[1] != client]


guard = LoginGuard()


def _client(request: Request) -> str:
    """Endereço de quem pede: o Railway o entrega em X-Real-IP."""
    return request.headers.get("x-real-ip") or (request.client.host if request.client else "")


class Credentials(BaseModel):
    email: str
    password: str


class User(BaseModel):
    id: int
    email: str
    session_id: str


def current_user(request: Request) -> User:
    token = request.cookies.get(COOKIE, "")
    if token:
        with get_session(DEFAULT_DATABASE_PATH) as session:
            row = (
                session.query(AuthSession, InstitutionalUser)
                .join(InstitutionalUser, InstitutionalUser.id == AuthSession.user_id)
                .filter(
                    AuthSession.session_id == token,
                    AuthSession.status == "active",
                    AuthSession.runtime_origin == ORIGIN,
                    InstitutionalUser.status == "active",
                    InstitutionalUser.role == ROLE,
                )
                .one_or_none()
            )
            if row is not None:
                started = row[0].created_at
                started = started if started.tzinfo else started.replace(tzinfo=UTC)
                if datetime.now(UTC) - started < SESSION_LIFE:
                    return User(id=row[1].id, email=row[1].email, session_id=token)
    raise HTTPException(401, "Entre com seu e-mail e senha.")


CurrentUser = Annotated[User, Depends(current_user)]


def _bootstrap_admin(service: AuthenticationService) -> None:
    """Cria o primeiro usuário pelas variáveis do servidor, como o painel atual faz."""
    email = os.getenv("LOTOIA_ADMIN_EMAIL", "").strip()
    password = os.getenv("LOTOIA_ADMIN_PASSWORD", "").strip()
    if not email or not password:
        return
    with get_session(DEFAULT_DATABASE_PATH) as session:
        if session.query(InstitutionalUser.id).first() is not None:
            return
    service.register_user(
        email=email, password=password, role=ROLE, metadata_json={"source": ORIGIN}
    )


@router.post("/login")
def login(credentials: Credentials, request: Request, response: Response) -> dict[str, str]:
    client = _client(request)
    if guard.blocked(client):
        raise HTTPException(429, "Muitas tentativas. Espere 15 minutos e tente de novo.")
    service = AuthenticationService(DEFAULT_DATABASE_PATH)
    _bootstrap_admin(service)
    try:
        result = service.login(
            LoginRequest(email=credentials.email, password=credentials.password),
            runtime_origin=ORIGIN,
            user_agent="painel_novo",
        )
    except (ValueError, ValidationError):
        guard.failed(client)
        raise HTTPException(401, "E-mail ou senha incorretos.") from None
    if result.user.role != ROLE:
        raise HTTPException(403, "Este usuário não tem acesso ao painel.")
    guard.reset(client)
    response.set_cookie(
        COOKIE,
        result.session_id,
        max_age=int(SESSION_LIFE.total_seconds()),
        httponly=True,
        secure=is_cloud_production_runtime(),
        samesite="strict",
    )
    return {"email": result.user.email}


@router.post("/logout")
def logout(user: CurrentUser, response: Response) -> dict[str, bool]:
    AuthenticationService(DEFAULT_DATABASE_PATH).logout(
        user_id=user.id, session_id=user.session_id, runtime_origin=ORIGIN
    )
    response.delete_cookie(COOKIE)
    return {"ok": True}


@router.get("/me")
def me(user: CurrentUser) -> dict[str, str]:
    return {"email": user.email}
