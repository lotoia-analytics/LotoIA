from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

import pytest
import requests

from lotoia.ingestion.api_loterias_client import API_LOTERIAS_URL, SAO_PAULO
from lotoia.ingestion.caixa_api_client import CaixaApiClient

TOKEN = "token-secreto"
TODAY = datetime.now(SAO_PAULO).strftime("%d/%m/%Y")
NUMBERS = [f"{n:02d}" for n in range(1, 16)]


def _paid(**changes: Any) -> dict[str, Any]:
    data = {
        "numero_concurso": "3862",
        "data_concurso": TODAY,
        "dezenas": NUMBERS,
        "premiacao": [{"faixa": 5, "numero_ganhadores": 9, "valor_premio": 7, "quantidade_acertos": "11 acertos"}],
        "rateio_processamento": False,
    }
    return data | changes


class _Response:
    def __init__(self, status: int, payload: Any) -> None:
        self.status_code = status
        self.payload = payload
        self.headers: dict[str, str] = {}
        self.text = ""

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))

    def json(self) -> Any:
        return self.payload


class _Session:
    """A Caixa recusa; a API Loterias e o espelho respondem."""

    def __init__(self, paid: Any) -> None:
        self.paid = paid
        self.urls: list[str] = []

    def get(self, url: str, **_: Any) -> _Response:
        self.urls.append(url)
        if url == API_LOTERIAS_URL:
            if isinstance(self.paid, Exception):
                raise self.paid
            return _Response(200, self.paid)
        if "herokuapp" in url:
            return _Response(200, {"concurso": 3861, "data": "22/12/2026", "dezenas": NUMBERS, "premiacoes": []})
        return _Response(403, None)


def _client(session: _Session) -> CaixaApiClient:
    return CaixaApiClient(session=session, max_retries=1)  # type: ignore[arg-type]


def test_complete_paid_result_wins_over_the_mirror(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APILOTERIAS_TOKEN", TOKEN)
    session = _Session(_paid())
    result = _client(session).fetch_latest()

    assert result.contest_number == 3862
    assert result.raw_payload["listaRateioPremio"][0]["valorPremio"] == 7
    assert TOKEN not in str(result)
    assert not any("herokuapp" in url for url in session.urls)


@pytest.mark.parametrize(
    "paid",
    [
        _paid(rateio_processamento=True),
        _paid(premiacao=[]),
        _paid(premiacao=None),
        _paid(dezenas=NUMBERS[:5]),
        _paid(data_concurso="29/10/2021"),
        _paid(data_concurso=(datetime.now(SAO_PAULO) + timedelta(days=1)).strftime("%d/%m/%Y")),
        [],
        requests.ConnectionError(f"falha em {API_LOTERIAS_URL}?token={TOKEN}"),
    ],
)
def test_falls_back_to_the_mirror_without_leaking_the_token(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, paid: Any
) -> None:
    monkeypatch.setenv("APILOTERIAS_TOKEN", TOKEN)
    client = _client(_Session(paid))
    with caplog.at_level(logging.DEBUG):
        assert client.fetch_latest().contest_number == 3861
    assert "API_LOTERIAS_UNAVAILABLE" in caplog.text
    assert TOKEN not in caplog.text + client.last_request_url + client.last_error_message


def test_another_contest_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APILOTERIAS_TOKEN", TOKEN)
    assert _client(_Session(_paid(numero_concurso="2360"))).fetch_contest(3861).contest_number == 3861


def test_without_token_the_paid_source_is_not_called(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APILOTERIAS_TOKEN", raising=False)
    session = _Session(_paid())
    assert _client(session).fetch_latest().contest_number == 3861
    assert API_LOTERIAS_URL not in session.urls
