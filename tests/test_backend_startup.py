from __future__ import annotations


def test_backend_app_imports_and_exposes_client_routes() -> None:
    from backend.main import app, health_check

    paths = set(app.openapi()["paths"])
    assert {"/health", "/asaas/webhook", "/whatsapp/webhook", "/client/activate"} <= paths
    assert health_check()["status"] == "ok"


def test_client_routes_closed_without_admin_token(monkeypatch) -> None:
    import pytest
    from fastapi import HTTPException

    from backend.whatsapp import require_admin_token

    monkeypatch.delenv("LOTOIA_ADMIN_TOKEN", raising=False)
    with pytest.raises(HTTPException):
        require_admin_token("")
    monkeypatch.setenv("LOTOIA_ADMIN_TOKEN", "segredo")
    with pytest.raises(HTTPException):
        require_admin_token("errado")
    assert require_admin_token("segredo") is None
