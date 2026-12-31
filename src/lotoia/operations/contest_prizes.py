"""Valores dos prêmios de cada concurso: leitura e preenchimento do que falta."""

from __future__ import annotations

import json
import logging
from collections.abc import Collection
from datetime import datetime, timedelta
from pathlib import Path
from typing import Protocol

from lotoia.database.database import (
    DEFAULT_DATABASE_PATH,
    ImportedContest,
    LotofacilOfficialHistory,
    LotoiaClientGeneration,
    ReconciliationRun,
    get_session,
)
from lotoia.ingestion.caixa_api_client import CaixaContestResult
from lotoia.statistics.prize_value import parse_contest_prizes

logger = logging.getLogger(__name__)

RETRY_INTERVAL = timedelta(hours=1)
MAX_FETCHES_PER_RUN = 10
# Mesmo sem lote nem cliente, um concurso recente é tentado até o valor sair.
RECENT_CONTESTS = 30


class ContestSource(Protocol):
    def fetch_contest(self, contest_number: int) -> CaixaContestResult: ...


def load_contest_prizes(
    db_path: str | Path = DEFAULT_DATABASE_PATH, *, contests: Collection[int]
) -> dict[int, dict[int, float]]:
    """Valores por concurso e por acertos; concurso sem valores vem vazio."""
    with get_session(db_path) as session:
        rows = session.query(
            LotofacilOfficialHistory.contest_number,
            LotofacilOfficialHistory.metadata_json,
        ).filter(LotofacilOfficialHistory.contest_number.in_(list(contests)))
        found = {int(number): parse_contest_prizes(metadata) for number, metadata in rows}
    return {int(number): found.get(int(number), {}) for number in contests}


def load_prize_rows(db_path: str | Path = DEFAULT_DATABASE_PATH) -> list[tuple[int, int, float, int]]:
    """Concurso, acertos, valor e ganhadores de cada faixa já gravada."""
    with get_session(db_path) as session:
        found = (
            session.query(LotofacilOfficialHistory.contest_number, LotofacilOfficialHistory.metadata_json)
            .filter(
                LotofacilOfficialHistory.is_valid == 1,
                LotofacilOfficialHistory.metadata_json.contains("listaRateioPremio"),
            )
            .all()
        )
    rows: dict[tuple[int, int], tuple[int, int, float, int]] = {}
    for contest, metadata in found:
        try:
            tiers = json.loads(metadata or "{}").get("listaRateioPremio") or []
            for tier in tiers:
                hits = 16 - int(tier.get("faixa") or 0)
                if 11 <= hits <= 15:
                    rows[int(contest), hits] = (
                        int(contest),
                        hits,
                        float(tier.get("valorPremio") or 0),
                        int(tier.get("numeroDeGanhadores") or 0),
                    )
        except (ValueError, TypeError, AttributeError):
            continue  # Um registro ilegível não impede a leitura dos outros.
    return list(rows.values())


def _contests_without_prizes(db_path: str | Path) -> list[int]:
    """Concursos recentes ou usados numa conferência ou num pedido de cliente, ainda sem valores."""
    with get_session(db_path) as session:
        used = {
            int(number)
            for column in (ReconciliationRun.contest_id, LotoiaClientGeneration.concurso_alvo)
            for (number,) in session.query(column).distinct()
            if number
        }
        recent = (
            session.query(LotofacilOfficialHistory.contest_number)
            .order_by(LotofacilOfficialHistory.contest_number.desc())
            .limit(RECENT_CONTESTS)
        )
        used.update(int(number) for (number,) in recent)
        rows = (
            session.query(
                LotofacilOfficialHistory.contest_number,
                LotofacilOfficialHistory.metadata_json,
            )
            .filter(LotofacilOfficialHistory.contest_number.in_(used))
            .order_by(LotofacilOfficialHistory.contest_number.desc())
            .all()
        )
    # Todo concurso paga a faixa de 11 acertos: sem ela, os valores ainda não saíram.
    return [int(number) for number, metadata in rows if 11 not in parse_contest_prizes(metadata)]


def _save_prizes(db_path: str | Path, result: CaixaContestResult) -> bool:
    if 11 not in parse_contest_prizes(result.raw_payload):
        return False
    with get_session(db_path) as session:
        official = session.get(LotofacilOfficialHistory, result.contest_number)
        if official is None or {int(n) for n in official.numbers.split(",")} != set(result.numbers):
            logger.warning("CONTEST_PRIZES_MISMATCH contest=%s", result.contest_number)
            return False
        for row in (official, session.get(ImportedContest, result.contest_number)):
            if row is not None:
                metadata = json.loads(row.metadata_json or "{}")
                metadata["listaRateioPremio"] = result.raw_payload["listaRateioPremio"]
                row.metadata_json = json.dumps(metadata, ensure_ascii=False, sort_keys=True)
        session.commit()
    return True


class PrizeFiller:
    """Busca os valores que faltam. O último concurso é tentado sempre; os outros, a cada hora."""

    def __init__(self, source: ContestSource, db_path: str | Path = DEFAULT_DATABASE_PATH) -> None:
        self.source = source
        self.db_path = db_path
        self._attempts: dict[int, datetime] = {}

    def run(self, now: datetime) -> list[int]:
        missing = _contests_without_prizes(self.db_path)
        newest = max(missing, default=0)
        due = [
            number
            for number in missing
            if number == newest
            or number not in self._attempts
            or now - self._attempts[number] >= RETRY_INTERVAL
        ]
        filled = []
        for number in due[:MAX_FETCHES_PER_RUN]:
            self._attempts[number] = now
            try:
                if _save_prizes(self.db_path, self.source.fetch_contest(number)):
                    filled.append(number)
            except Exception as exc:  # noqa: BLE001 - um concurso não pode impedir os outros
                logger.warning("CONTEST_PRIZES_FAILED contest=%s error=%s", number, exc)
        if filled:
            logger.info("CONTEST_PRIZES_FILLED contests=%s", filled)
        return filled
