#!/usr/bin/env python3
"""Sincroniza os concursos da Lotofacil que faltam no PostgreSQL. Sai com erro se nao conseguir."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from lotoia.database.contest_repository import ContestRepository  # noqa: E402
from lotoia.ingestion.result_sync_service import ResultSyncService  # noqa: E402


def main() -> int:
    repository = ContestRepository()
    if repository.backend == "sqlite":
        print("DATABASE_URL ausente: a sincronizacao exige o PostgreSQL.")
        return 1
    summary = ResultSyncService(repository=repository).sync_latest()
    print(f"estado={summary.commit_state} ultimo={summary.latest_contest} gravados={summary.synced_contests}")
    print(f"fonte={summary.source}")
    if summary.commit_state != "ok" or summary.fallback_used:
        print(f"erro={summary.error_message}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
