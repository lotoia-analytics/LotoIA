from __future__ import annotations

from pathlib import Path

from lotoia.database.contest_repository import ContestRepository
from lotoia.database.database import LotofacilOfficialHistory, get_session
from lotoia.ingestion.caixa_api_client import CaixaApiClient, CaixaContestResult
from lotoia.ingestion.result_sync_service import ResultSyncService


def test_caixa_api_client_normalizes_payload_and_retries(monkeypatch) -> None:
    calls: list[str] = []

    class FakeResponse:
        def __init__(self, payload: dict[str, object]) -> None:
            self._payload = payload
            self.status_code = 200
            self.headers: dict[str, str] = {}
            self.text = str(payload)

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, object]:
            return self._payload

    class FakeSession:
        def __init__(self) -> None:
            self.attempt = 0

        def get(self, url: str, timeout: float, headers: dict[str, str]) -> FakeResponse:
            calls.append(url)
            self.attempt += 1
            if self.attempt == 1:
                raise OSError("temporary network failure")
            return FakeResponse(
                {
                    "numero": 3690,
                    "dataApuracao": "20/05/2026",
                    "listaDezenas": ["01", "02", "03", "04", "05", "06", "07", "08", "09", "10", "11", "12", "13", "14", "15"],
                }
            )

    monkeypatch.setattr("lotoia.ingestion.caixa_api_client.time.sleep", lambda *_: None)
    client = CaixaApiClient(session=FakeSession(), max_retries=2, retry_backoff_seconds=0.0)

    result = client.fetch_latest()

    assert isinstance(result, CaixaContestResult)
    assert result.contest_number == 3690
    assert result.draw_date == "20/05/2026"
    assert result.numbers == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15]
    assert calls == [client.base_url, client.base_url]


def test_result_sync_service_persists_official_result_metadata(tmp_path: Path) -> None:
    db_path = tmp_path / "lotoia.db"
    repository = ContestRepository(db_path)

    class FakeClient:
        base_url = "https://example.test/api/lotofacil"

        def fetch_latest(self) -> CaixaContestResult:
            return CaixaContestResult(
                contest_number=3690,
                draw_date="20/05/2026",
                numbers=list(range(1, 16)),
                source_url=self.base_url,
                raw_payload={"numero": 3690, "dataApuracao": "20/05/2026", "listaDezenas": [f"{n:02d}" for n in range(1, 16)]},
            )

        def fetch_contest(self, contest_number: int) -> CaixaContestResult:
            raise AssertionError(f"Unexpected fetch_contest for {contest_number}")

    service = ResultSyncService(client=FakeClient(), repository=repository)

    summary = service.sync_latest()
    latest_record = repository.get_latest_contest_record()

    assert summary.latest_contest == 3690
    assert summary.synced_contests == [3690]
    assert summary.persisted_contests == 1
    assert latest_record is not None
    assert latest_record["concurso"] == 3690
    assert latest_record["dezenas"] == [f"{n:02d}" for n in range(1, 16)]
    assert '"numero": 3690' in latest_record["metadata_json"]


def test_result_sync_service_syncs_small_missing_gap(tmp_path: Path) -> None:
    db_path = tmp_path / "lotoia.db"
    repository = ContestRepository(db_path)
    repository.create_table()
    repository.save_contest(
        {
            "concurso": 3689,
            "data": "18/05/2026",
            "dezenas": [f"{n:02d}" for n in range(1, 16)],
            "metadata_json": {"numero": 3689, "dataApuracao": "18/05/2026"},
        }
    )

    class FakeClient:
        base_url = "https://example.test/api/lotofacil"

        def fetch_latest(self) -> CaixaContestResult:
            return CaixaContestResult(
                contest_number=3690,
                draw_date="20/05/2026",
                numbers=list(range(1, 16)),
                source_url=self.base_url,
                raw_payload={"numero": 3690, "dataApuracao": "20/05/2026", "listaDezenas": [f"{n:02d}" for n in range(1, 16)]},
            )

        def fetch_contest(self, contest_number: int) -> CaixaContestResult:
            return CaixaContestResult(
                contest_number=contest_number,
                draw_date="19/05/2026" if contest_number == 3689 else "20/05/2026",
                numbers=list(range(1, 16)),
                source_url=self.base_url,
                raw_payload={"numero": contest_number, "dataApuracao": "19/05/2026", "listaDezenas": [f"{n:02d}" for n in range(1, 16)]},
            )

    service = ResultSyncService(client=FakeClient(), repository=repository)
    summary = service.sync_latest()

    assert summary.synced_contests == [3690]
    assert repository.get_contest(3690) is not None


def test_result_sync_service_uses_controlled_fallback_when_latest_request_is_forbidden(tmp_path: Path) -> None:
    db_path = tmp_path / "lotoia.db"
    repository = ContestRepository(db_path)

    class FakeClient:
        base_url = "https://example.test/api/lotofacil"

        def __init__(self) -> None:
            self.last_http_status = 403

        def fetch_latest(self) -> CaixaContestResult:
            raise RuntimeError("HTTP 403 ao consultar a API oficial da Caixa.")

        def fetch_contest(self, contest_number: int) -> CaixaContestResult:
            raise AssertionError(f"Unexpected fetch_contest for {contest_number}")

    service = ResultSyncService(client=FakeClient(), repository=repository)

    summary = service.sync_latest()
    latest_record = repository.get_latest_contest_record()

    csv_latest = repository.get_csv_latest_contest()
    assert csv_latest is not None
    assert summary.latest_contest == csv_latest
    assert summary.synced_contests == [csv_latest]
    assert summary.fallback_used is True
    assert summary.commit_state == "ok"
    assert latest_record is not None
    assert int(latest_record["concurso"]) == csv_latest


def test_confirm_sync_persistence_requires_both_tables(tmp_path: Path) -> None:
    db_path = tmp_path / "lotoia.db"
    repository = ContestRepository(db_path)
    repository.create_table()
    repository.save_contest(
        {
            "concurso": 3708,
            "data": "10/06/2026",
            "dezenas": [f"{n:02d}" for n in range(1, 16)],
            "metadata_json": {"numero": 3708},
        }
    )

    assert repository.confirm_sync_persistence(3708)["ok"] is True
    assert repository.get_official_history_max_contest() == 3708
    assert repository.get_last_contest() == 3708

    with get_session(db_path) as session:
        session.query(LotofacilOfficialHistory).filter(LotofacilOfficialHistory.contest_number == 3708).delete()
        session.commit()

    confirmation = repository.confirm_sync_persistence(3708)
    assert confirmation["ok"] is False
    assert confirmation["official_history_found"] is False


def test_result_sync_service_confirms_postgresql_after_sync(tmp_path: Path) -> None:
    db_path = tmp_path / "lotoia.db"
    repository = ContestRepository(db_path)

    class FakeClient:
        base_url = "https://example.test/api/lotofacil"

        def fetch_latest(self) -> CaixaContestResult:
            return CaixaContestResult(
                contest_number=3708,
                draw_date="10/06/2026",
                numbers=list(range(1, 16)),
                source_url=self.base_url,
                raw_payload={"numero": 3708, "dataApuracao": "10/06/2026", "listaDezenas": [f"{n:02d}" for n in range(1, 16)]},
            )

        def fetch_contest(self, contest_number: int) -> CaixaContestResult:
            raise AssertionError(contest_number)

    service = ResultSyncService(client=FakeClient(), repository=repository)
    summary = service.sync_latest()

    assert summary.commit_state == "ok"
    assert summary.latest_contest == 3708
    assert repository.confirm_sync_persistence(3708)["ok"] is True
    assert repository.get_official_history_max_contest() == 3708


def test_contest_repository_restores_missing_official_history_row(tmp_path: Path) -> None:
    db_path = tmp_path / "lotoia.db"
    repository = ContestRepository(db_path)
    repository.create_table()
    repository.save_contest(
        {
            "concurso": 3697,
            "data": "29/05/2026",
            "dezenas": [f"{n:02d}" for n in range(1, 16)],
            "metadata_json": {"numero": 3697, "dataApuracao": "29/05/2026"},
        }
    )
    repository.save_contest(
        {
            "concurso": 3698,
            "data": "30/05/2026",
            "dezenas": [f"{n:02d}" for n in range(1, 16)],
            "metadata_json": {"numero": 3698, "dataApuracao": "30/05/2026"},
        }
    )

    with get_session(db_path) as session:
        session.query(LotofacilOfficialHistory).filter(LotofacilOfficialHistory.contest_number == 3698).delete()
        session.commit()
        before_count = session.query(LotofacilOfficialHistory).count()

    repository.sync_official_history_from_imported_contests()

    with get_session(db_path) as session:
        after_count = session.query(LotofacilOfficialHistory).count()
        latest = (
            session.query(LotofacilOfficialHistory)
            .order_by(LotofacilOfficialHistory.contest_number.desc())
            .first()
        )

    assert after_count == before_count + 1
    assert latest is not None
    assert latest.contest_number == 3698


def _contest(number: int) -> CaixaContestResult:
    numbers = list(range(1, 16))
    return CaixaContestResult(
        contest_number=number,
        draw_date="22/06/2026",
        numbers=numbers,
        source_url="https://example.test",
        raw_payload={"numero": number, "listaDezenas": [f"{n:02d}" for n in numbers]},
    )


class _RangeClient:
    base_url = "https://example.test/api/lotofacil"

    def __init__(self, latest: int, broken: int | None = None) -> None:
        self.latest = latest
        self.broken = broken

    def fetch_latest(self) -> CaixaContestResult:
        return _contest(self.latest)

    def fetch_contest(self, contest_number: int) -> CaixaContestResult:
        if contest_number == self.broken:
            raise RuntimeError("indisponivel")
        return _contest(contest_number)


def test_sync_latest_fills_large_gap_without_holes(tmp_path: Path) -> None:
    repository = ContestRepository(tmp_path / "lotoia.db")
    repository.create_table()
    repository.save_contest(_contest(3716).to_contest_record())

    summary = ResultSyncService(client=_RangeClient(3760), repository=repository).sync_latest()

    assert summary.commit_state == "ok"
    assert summary.synced_contests == list(range(3717, 3761))


def test_sync_latest_stops_at_first_failure_and_resumes(tmp_path: Path) -> None:
    repository = ContestRepository(tmp_path / "lotoia.db")
    repository.create_table()
    repository.save_contest(_contest(3716).to_contest_record())

    failed = ResultSyncService(client=_RangeClient(3720, broken=3718), repository=repository).sync_latest()
    assert failed.commit_state == "failed"
    assert repository.get_last_contest() == 3717

    resumed = ResultSyncService(client=_RangeClient(3720), repository=repository).sync_latest()
    assert resumed.synced_contests == [3718, 3719, 3720]


def test_forbidden_fallback_never_overwrites_newer_database(tmp_path: Path) -> None:
    repository = ContestRepository(tmp_path / "lotoia.db")
    repository.create_table()
    repository.save_contest(_contest(3860).to_contest_record())

    class ForbiddenClient:
        base_url = "https://example.test/api/lotofacil"
        last_http_status = 403

        def fetch_latest(self) -> CaixaContestResult:
            raise RuntimeError("HTTP 403")

    summary = ResultSyncService(client=ForbiddenClient(), repository=repository).sync_latest()

    assert summary.commit_state == "failed"
    assert summary.synced_contests == []
    assert [row["concurso"] for row in repository.get_all_contests()] == [3860]


def test_client_uses_mirror_when_caixa_is_forbidden() -> None:
    dezenas = ["02", "03", "04", "05", "07", "09", "10", "12", "16", "17", "18", "19", "20", "22", "25"]

    class Response:
        headers: dict[str, str] = {}
        text = ""

        def __init__(self, status_code: int) -> None:
            self.status_code = status_code

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, object]:
            return {"concurso": 3860, "data": "21/12/2026", "dezenas": dezenas}

    class Session:
        def get(self, url: str, timeout: float, headers: dict[str, str]) -> Response:
            return Response(403 if "caixa.gov.br" in url else 200)

    client = CaixaApiClient(session=Session(), max_retries=1)
    result = client.fetch_latest()

    assert result.contest_number == 3860
    assert result.draw_date == "21/12/2026"
    assert result.source_url.endswith("/latest")
    assert result.to_contest_record()["dezenas"] == dezenas
