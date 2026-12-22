from __future__ import annotations


def test_backend_app_imports_and_exposes_client_routes() -> None:
    from backend.main import app, health_check

    paths = set(app.openapi()["paths"])
    assert {"/health", "/asaas/webhook", "/whatsapp/webhook", "/client/activate"} <= paths
    assert health_check()["status"] == "ok"
