"""O Messenger foi desligado: os endereços dele não existem mais, e os outros seguem."""

from __future__ import annotations

from backend.main import app


def test_messenger_routes_are_gone_and_the_others_stay() -> None:
    paths = set(app.openapi()["paths"])
    assert not [path for path in paths if "messenger" in path]
    assert {"/health", "/whatsapp/webhook", "/asaas/webhook"} <= paths
