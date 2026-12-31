from __future__ import annotations

import threading
import time
from typing import Any

import pytest
import requests
from fastapi.testclient import TestClient

import backend.whatsapp as whatsapp_routes
from backend.main import app
from lotoia.clients.webhook_origin import TOKEN_HEADER, WebhookOrigin, start_webhook_origin

BOT_URL = "https://bot.example/whatsapp/webhook"


class _Response:
    def __init__(self, data: Any, status: int = 200) -> None:
        self.data, self.status = data, status

    def json(self) -> Any:
        return self.data

    def raise_for_status(self) -> None:
        if self.status >= 400:
            raise requests.HTTPError(str(self.status))


class FakeEvolution:
    """Guarda o webhook da instância como a Evolution 2.x."""

    def __init__(self, *, keeps_headers: bool = True, **webhook: Any) -> None:
        self.webhook: Any = {
            "enabled": True,
            "url": BOT_URL,
            "events": ["MESSAGES_UPSERT", "CONNECTION_UPDATE"],
            "headers": None,
            "webhookByEvents": False,
            "webhookBase64": True,
            **webhook,
        }
        self.keeps_headers = keeps_headers
        self.down = False
        self.saves = 0

    def get(self, url: str, **_: Any) -> _Response:
        assert url == "https://evo.example/webhook/find/bot"
        if self.down:
            raise requests.ConnectionError
        return _Response(self.webhook)

    def post(self, url: str, json: dict[str, Any], **_: Any) -> _Response:
        assert url == "https://evo.example/webhook/set/bot"
        self.saves += 1
        sent = json["webhook"]
        self.webhook = {
            "enabled": sent["enabled"],
            "url": sent["url"],
            "events": sent["events"],
            "headers": sent["headers"] if self.keeps_headers else None,
            "webhookByEvents": sent["byEvents"],
            "webhookBase64": sent["base64"],
        }
        return _Response(self.webhook, 201)


def _origin(evolution: FakeEvolution) -> WebhookOrigin:
    return WebhookOrigin(
        base_url="https://evo.example/", api_key="chave", instance="bot", session=evolution
    )


def test_sync_saves_token_and_keeps_the_rest_of_the_webhook() -> None:
    evolution = FakeEvolution(headers={"x-outro": "1"})
    before = dict(evolution.webhook)
    origin = _origin(evolution)

    assert origin.accepts(None)
    assert origin.sync()

    token = evolution.webhook["headers"][TOKEN_HEADER]
    assert evolution.webhook == {**before, "headers": {"x-outro": "1", TOKEN_HEADER: token}}
    assert origin.accepts(token)
    assert not origin.accepts(None)
    assert not origin.accepts("errada")
    assert not origin.accepts("ção")
    assert origin.sync()
    assert evolution.saves == 1


@pytest.mark.parametrize(
    "evolution",
    [
        FakeEvolution(keeps_headers=False),
        FakeEvolution(enabled=False),
        FakeEvolution(url="https://outro.example/hook"),
        FakeEvolution(events=["CONNECTION_UPDATE"]),
    ],
)
def test_token_is_not_required_until_evolution_has_it(evolution: FakeEvolution) -> None:
    origin = _origin(evolution)
    assert not origin.sync()
    assert origin.accepts(None)


def test_missing_instance_webhook_is_left_alone() -> None:
    evolution = FakeEvolution()
    evolution.webhook = None
    origin = _origin(evolution)
    assert not origin.sync()
    assert evolution.saves == 0


def test_recreated_instance_gets_the_token_back() -> None:
    evolution = FakeEvolution()
    origin = _origin(evolution)
    origin.sync()
    token = evolution.webhook["headers"][TOKEN_HEADER]
    evolution.webhook["headers"] = None

    assert not origin.accepts(None)
    assert origin.sync()
    assert evolution.webhook["headers"][TOKEN_HEADER] == token


def test_loop_retries_while_evolution_is_down(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("lotoia.clients.webhook_origin.RETRY_SECONDS", 0.01)
    evolution = FakeEvolution()
    evolution.down = True
    origin = _origin(evolution)
    stop = threading.Event()
    thread = start_webhook_origin(stop, origin)
    assert thread is not None
    time.sleep(0.05)
    assert not origin.confirmed
    evolution.down = False
    deadline = time.monotonic() + 5
    while not origin.confirmed and time.monotonic() < deadline:
        time.sleep(0.01)
    stop.set()
    thread.join(timeout=5)
    assert origin.confirmed
    assert not thread.is_alive()


def test_route_requires_token_after_sync(monkeypatch: pytest.MonkeyPatch) -> None:
    handled: list[dict[str, Any]] = []

    def deliver(payload: dict[str, Any], **_: Any) -> dict[str, Any]:
        handled.append(payload)
        return {"status": "ok"}

    evolution = FakeEvolution()
    origin = _origin(evolution)
    monkeypatch.setattr(whatsapp_routes, "webhook_origin", origin)
    monkeypatch.setattr(whatsapp_routes, "deliver_whatsapp_webhook", deliver)
    client = TestClient(app)

    assert client.post("/whatsapp/webhook", json={"n": 1}).status_code == 200
    origin.sync()
    assert client.post("/whatsapp/webhook", json={"n": 2}).status_code == 401
    assert client.post("/whatsapp/webhook", json={"n": 3}, headers=evolution.webhook["headers"]).status_code == 200
    assert [item["n"] for item in handled] == [1, 3]
    assert client.get("/health").status_code == 200
