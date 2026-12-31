from __future__ import annotations

import json
import logging
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
import requests

from lotoia.clients import connection_watch as cw
from lotoia.clients.evolution_client import EvolutionApiClient


class Scene:
    def __init__(self) -> None:
        self.state, self.now, self.deliver = "open", 1_800_000_000.0, True
        self.sent: list[str] = []
        self.watch = cw.ConnectionWatch(lambda: self.state, self._send, clock=lambda: self.now)

    def _send(self, text: str, *, silent: bool = False) -> bool:
        if self.deliver:
            self.sent.append(("silent " if silent else "") + text)
        return self.deliver

    def run(self, state: str, minutes: int) -> list[str]:
        self.state, before = state, len(self.sent)
        for _ in range(minutes):
            self.watch.check()
            self.now += 60
        return self.sent[before:]


def test_warns_once_when_it_drops_and_once_when_it_returns() -> None:
    scene = Scene()
    assert [text[:6] for text in scene.run("open", 5)] == ["silent"]
    dropped = scene.run("close", 60)
    assert len(dropped) == 1 and "caiu" in dropped[0]
    returned = scene.run("open", 5)
    assert len(returned) == 1 and "voltou" in returned[0]


def test_short_reconnection_is_not_reported() -> None:
    scene = Scene()
    scene.run("open", 1)
    assert scene.run("connecting", 3) == []
    assert scene.run("open", 5) == []


def test_reminds_every_twelve_hours() -> None:
    assert len(Scene().run("close", 25 * 60)) == 3


def test_failed_delivery_is_tried_again() -> None:
    scene = Scene()
    scene.deliver = False
    scene.run("close", 10)
    scene.deliver = True
    assert len(scene.run("close", 5)) == 1
    scene.deliver = False
    scene.run("open", 2)
    scene.deliver = True
    assert "voltou" in scene.run("open", 1)[0]


def test_unreachable_service_has_its_own_text() -> None:
    assert "sem resposta" in Scene().run(cw.UNREACHABLE, 5)[0]


@pytest.fixture
def evolution() -> Iterator[tuple[EvolutionApiClient, dict[str, object]]]:
    reply: dict[str, object] = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            reply["path"], reply["key"] = self.path, self.headers["apikey"]
            self.send_response(int(str(reply["status"])))
            self.end_headers()
            self.wfile.write(str(reply["body"]).encode())

        def log_message(self, *_: object) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    session = requests.Session()
    session.trust_env = False
    yield (
        EvolutionApiClient(
            base_url=f"http://127.0.0.1:{server.server_port}", api_key="k", instance="bot", session=session
        ),
        reply,
    )
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (200, json.dumps({"instance": {"instanceName": "bot", "state": "open"}}), "open"),
        (200, json.dumps({"instance": {"instanceName": "bot", "state": "close"}}), "close"),
        (200, json.dumps({"instance": {"instanceName": "bot"}}), "close"),
        (404, "{}", "missing"),
        (502, "x", cw.UNREACHABLE),
        (200, "<html>", cw.UNREACHABLE),
        (200, "[]", cw.UNREACHABLE),
    ],
)
def test_reads_state_from_evolution(evolution, status: int, body: str, expected: str) -> None:
    client, reply = evolution
    reply.update(status=status, body=body)
    assert cw.read_connection_state(client) == expected
    assert reply["path"] == "/instance/connectionState/bot" and reply["key"] == "k"


def test_token_never_reaches_the_log(caplog: pytest.LogCaptureFixture) -> None:
    class Broken:
        def post(self, url: str, **_: object) -> None:
            raise requests.ConnectionError(f"failed {url}")

    with caplog.at_level(logging.DEBUG):
        assert cw.TelegramAlert(token="SEGREDO", chat_id="1", session=Broken()).send("oi") is False  # type: ignore[arg-type]
    assert "ConnectionError" in caplog.text and "SEGREDO" not in caplog.text


def test_stays_off_without_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OWNER_ALERT_TELEGRAM_TOKEN", raising=False)
    monkeypatch.delenv("OWNER_ALERT_TELEGRAM_CHAT_ID", raising=False)
    assert cw.start_connection_watch(threading.Event()) is None
