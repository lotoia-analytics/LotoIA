from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from lotoia.database.contest_repository import ContestRepository
from lotoia.ingestion.auto_sync import SAO_PAULO, ResultAutoSync, is_result_pending
from lotoia.ingestion.caixa_api_client import CaixaContestResult
from lotoia.ingestion.result_sync_service import ResultSyncService


def _at(text: str) -> datetime:
    return datetime.strptime(text, "%d/%m/%Y %H:%M").replace(tzinfo=SAO_PAULO)


def _contest(number: int, date: str) -> CaixaContestResult:
    return CaixaContestResult(number, date, list(range(1, 16)), "https://example.test", {"numero": number})


class _Client:
    base_url = "https://example.test"

    def __init__(self) -> None:
        self.latest = _contest(3860, "21/12/2026")
        self.calls = 0

    def fetch_latest(self) -> CaixaContestResult:
        self.calls += 1
        return self.latest


@pytest.mark.parametrize(
    ("latest", "now", "expected"),
    [
        ("21/12/2026", "22/12/2026 20:59", False),
        ("21/12/2026", "22/12/2026 21:00", True),
        ("21/12/2026", "23/12/2026 08:00", True),
        ("22/12/2026", "23/12/2026 08:00", False),
        ("18/12/2026", "19/12/2026 22:00", False),  # sábado não tem sorteio
        ("18/12/2026", "20/12/2026 10:59", False),
        ("18/12/2026", "20/12/2026 11:00", True),  # domingo é às 11h
        ("23/12/2026", "24/12/2026 16:59", False),
        ("23/12/2026", "24/12/2026 17:00", True),  # véspera de Natal é às 17h
        ("24/12/2026", "25/12/2026 22:00", False),  # Natal não tem sorteio
        (None, "22/12/2026 10:00", True),
    ],
)
def test_result_is_pending_only_after_a_draw(latest: str | None, now: str, expected: bool) -> None:
    assert is_result_pending(latest, _at(now)) is expected


def _auto_sync(tmp_path: Path) -> tuple[ResultAutoSync, _Client]:
    repository = ContestRepository(tmp_path / "lotoia.db")
    repository.create_table()
    client = _Client()
    repository.save_contest(client.latest.to_contest_record())
    return ResultAutoSync(repository, ResultSyncService(client=client, repository=repository)), client


def test_retries_until_result_appears_then_stops(tmp_path: Path) -> None:
    auto_sync, client = _auto_sync(tmp_path)

    assert auto_sync.tick(_at("22/12/2026 21:10")) == []
    assert auto_sync.tick(_at("22/12/2026 21:20")) == []
    client.latest = _contest(3861, "22/12/2026")
    assert auto_sync.tick(_at("22/12/2026 21:30")) == [3861]
    assert auto_sync.tick(_at("22/12/2026 21:40")) == []
    assert client.calls == 3


def test_checks_hourly_when_there_was_no_draw(tmp_path: Path) -> None:
    auto_sync, client = _auto_sync(tmp_path)

    for time in ("13:00", "13:10", "13:50", "14:00"):
        auto_sync.tick(_at(f"23/12/2026 {time}"))
    assert client.calls == 2


def test_saturday_night_is_checked_hourly_in_case_the_draw_was_moved(tmp_path: Path) -> None:
    auto_sync, client = _auto_sync(tmp_path)
    client.latest = _contest(3861, "18/12/2026")
    auto_sync.repository.save_contest(client.latest.to_contest_record())

    auto_sync.tick(_at("19/12/2026 20:50"))
    assert client.calls == 0
    auto_sync.tick(_at("19/12/2026 21:00"))
    auto_sync.tick(_at("19/12/2026 21:30"))
    assert client.calls == 1

    client.latest = _contest(3862, "19/12/2026")
    assert auto_sync.tick(_at("19/12/2026 22:00")) == [3862]
    assert auto_sync.tick(_at("19/12/2026 23:30")) == []
    assert client.calls == 2
