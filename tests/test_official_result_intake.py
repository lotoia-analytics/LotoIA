from __future__ import annotations

import hashlib
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import backend.official_result as endpoint
from backend.main import app
from lotoia.database.contest_repository import ContestRepository
from lotoia.ingestion import official_result_intake as intake

KEY = "chave-de-teste"
URL = "/internal/resultado-oficial"


def _at(text: str) -> datetime:
    return datetime.strptime(text, "%d/%m/%Y %H:%M").replace(tzinfo=intake.SAO_PAULO)


def _payload(number: int, date: str, *, prize: float = 7.0, first: int = 1) -> dict[str, Any]:
    return {
        "numero": number,
        "dataApuracao": date,
        "listaDezenas": [f"{n:02d}" for n in range(first, first + 15)],
        "listaRateioPremio": [{"faixa": 5, "valorPremio": prize}],
        "tipoJogo": "LOTOFACIL",
    }


@pytest.fixture
def repository(tmp_path: Path) -> ContestRepository:
    repo = ContestRepository(tmp_path / "lotoia.db")
    repo.create_table()
    repo.save_contest(
        {
            "concurso": 3861,
            "data": "22/12/2026",
            "dezenas": [f"{n:02d}" for n in range(1, 16)],
            "metadata_json": _payload(3861, "22/12/2026"),
        }
    )
    return repo


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        ("23/12/2026 20:59", None),
        ("23/12/2026 21:00", 3862),
        ("24/12/2026 09:00", 3862),
    ],
)
def test_asks_for_next_contest_only_after_the_draw(
    repository: ContestRepository, now: str, expected: int | None
) -> None:
    assert intake.next_wanted_contest(repository, _at(now)) == expected


def test_christmas_eve_draw_is_at_17h(repository: ContestRepository) -> None:
    intake.save_official_result(repository, _payload(3862, "23/12/2026"), _at("23/12/2026 21:30"))

    assert intake.next_wanted_contest(repository, _at("24/12/2026 16:59")) is None
    assert intake.next_wanted_contest(repository, _at("24/12/2026 17:00")) == 3863


def test_asks_again_until_prizes_are_published(repository: ContestRepository) -> None:
    now = _at("23/12/2026 21:30")
    assert intake.save_official_result(repository, _payload(3862, "23/12/2026", prize=0), now)["saved"]
    assert intake.next_wanted_contest(repository, now) == 3862
    assert not intake.save_official_result(repository, _payload(3862, "23/12/2026", prize=0), now)["saved"]

    assert intake.save_official_result(repository, _payload(3862, "23/12/2026"), now)["saved"]
    assert intake.next_wanted_contest(repository, now) is None


@pytest.mark.parametrize(
    "payload",
    [
        _payload(3861, "22/12/2026", first=2),
        _payload(3863, "23/12/2026"),
        _payload(3860, "21/12/2026"),
        _payload(3862, "22/12/2026"),
        _payload(3862, "24/12/2026"),
        _payload(3862, "23/12/2026") | {"tipoJogo": "QUINA"},
        _payload(3862, "23/12/2026") | {"listaDezenas": ["01"]},
        {},
    ],
)
def test_rejects_bad_results_without_saving(repository: ContestRepository, payload: dict[str, Any]) -> None:
    before = repository.get_latest_contest_record()
    with pytest.raises(intake.IntakeRejected):
        intake.save_official_result(repository, payload, _at("23/12/2026 21:30"))
    assert repository.get_latest_contest_record() == before


def test_endpoint_requires_the_key(repository: ContestRepository, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(endpoint, "ContestRepository", lambda _: ContestRepository(repository.db_path))
    monkeypatch.setattr(endpoint, "next_wanted_contest", lambda _: 3862)
    client = TestClient(app)
    good = {"X-LotoIA-Key": KEY}

    monkeypatch.setattr(intake, "INTAKE_KEY_SHA256", "")
    assert client.get(URL, headers=good).status_code == 401

    monkeypatch.setattr(intake, "INTAKE_KEY_SHA256", hashlib.sha256(KEY.encode()).hexdigest())
    assert client.get(URL).status_code == 401
    assert client.post(URL, json={}, headers={"X-LotoIA-Key": "outra"}).status_code == 401
    assert client.get(URL, headers=good).json() == {"concurso": 3862}
    assert client.post(URL, content=b"nada", headers=good).status_code == 422
    assert client.post(URL, content=b"x" * (endpoint.MAX_BODY_BYTES + 1), headers=good).status_code == 413
    assert client.post(URL, json=_payload(3861, "22/12/2026", first=2), headers=good).status_code == 409
    assert client.post(URL, json=_payload(3861, "22/12/2026"), headers=good).json()["saved"] is False
