"""Busca automática do resultado oficial enquanto a API estiver no ar.

O agendamento do GitHub Actions chega a atrasar horas e tenta uma vez só. Aqui, depois de
cada sorteio, a busca se repete até o concurso novo entrar no banco.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from lotoia.clients.draw_schedule import scheduled_draw
from lotoia.database.contest_repository import ContestRepository
from lotoia.database.database import DEFAULT_DATABASE_PATH
from lotoia.ingestion.result_sync_service import ResultSyncService
from lotoia.operations.contest_prizes import PrizeFiller

logger = logging.getLogger(__name__)

SAO_PAULO = ZoneInfo("America/Sao_Paulo")
CHECK_INTERVAL_SECONDS = 10 * 60
# A Caixa pode adiar um sorteio previsto: passadas estas horas sem resultado, a busca fica mais espaçada.
FREQUENT_CHECKS = timedelta(hours=15)
SLOW_INTERVAL = timedelta(hours=1)


SATURDAY = 5
# Em fim de semana de eleição, por exemplo, a Caixa antecipa o sorteio de domingo para sábado à noite.
MOVED_DRAW_TIME = time(21, 0)


def last_draw_at(now: datetime) -> datetime:
    """Horário do sorteio previsto mais recente, pelo calendário da Lotofácil."""
    current = now.astimezone(SAO_PAULO)
    day = current.date()
    while (draw := scheduled_draw(day)) is None or draw > current:
        day -= timedelta(days=1)
    return draw


def is_result_pending(latest_draw_date: str | None, now: datetime) -> bool:
    """Diz se o último resultado gravado é anterior ao sorteio mais recente."""
    try:
        latest = datetime.strptime(str(latest_draw_date or "").strip(), "%d/%m/%Y").date()
    except ValueError:
        return True
    return latest < last_draw_at(now).date()


def may_have_moved_draw(latest_draw_date: str | None, now: datetime) -> bool:
    """Diz se é sábado à noite, sem sorteio previsto, e nada foi gravado neste dia."""
    current = now.astimezone(SAO_PAULO)
    today = current.strftime("%d/%m/%Y")
    return (
        current.weekday() == SATURDAY
        and current.time() >= MOVED_DRAW_TIME
        and str(latest_draw_date or "").strip() != today
    )


class ResultAutoSync:
    def __init__(self, repository: ContestRepository, service: ResultSyncService) -> None:
        self.repository = repository
        self.service = service
        self._last_attempt: datetime | None = None

    def tick(self, now: datetime | None = None) -> list[int]:
        """Uma verificação. Devolve os concursos novos gravados."""
        current = now or datetime.now(SAO_PAULO)
        before = self.repository.get_latest_contest_record() or {}
        if is_result_pending(before.get("data"), current):
            waiting_long = current - last_draw_at(current) > FREQUENT_CHECKS
        elif may_have_moved_draw(before.get("data"), current):
            waiting_long = True
        else:
            return []
        if waiting_long and self._last_attempt and current - self._last_attempt < SLOW_INTERVAL:
            return []
        self._last_attempt = current

        summary = self.service.sync_latest()
        if summary.commit_state != "ok":
            logger.warning("RESULT_AUTO_SYNC_FAILED error=%s", summary.error_message)
            return []
        known = int(before.get("concurso") or 0)
        new = [number for number in summary.synced_contests if number > known]
        logger.info("RESULT_AUTO_SYNC latest=%s new=%s", summary.latest_contest, new)
        return new


def start_result_auto_sync(
    stop: threading.Event,
    *,
    db_path: Path = DEFAULT_DATABASE_PATH,
    after_check: Callable[[Path], None] | None = None,
) -> threading.Thread | None:
    """Liga a busca em segundo plano. Só roda com PostgreSQL, a base oficial.

    after_check roda depois de toda verificação, mesmo sem concurso novo: o resultado também
    pode ter sido gravado por outro caminho, como o GitHub Actions.
    """
    if ContestRepository(db_path).backend == "sqlite":
        return None

    def _loop() -> None:
        auto_sync: ResultAutoSync | None = None
        prizes: PrizeFiller | None = None
        while True:
            try:
                if auto_sync is None:
                    repository = ContestRepository(db_path)
                    service = ResultSyncService(repository=repository)
                    auto_sync = ResultAutoSync(repository, service)
                    prizes = PrizeFiller(service.client, db_path)
                auto_sync.tick()
            except Exception as exc:  # noqa: BLE001 - a rotina não pode parar
                logger.exception("RESULT_AUTO_SYNC_ERROR error=%s", exc)
            if prizes is not None:
                try:
                    # Antes dos avisos, para o valor já ir na mensagem.
                    prizes.run(datetime.now(SAO_PAULO))
                except Exception as exc:  # noqa: BLE001 - a rotina não pode parar
                    logger.exception("CONTEST_PRIZES_ERROR error=%s", exc)
            if after_check is not None:
                try:
                    after_check(db_path)
                except Exception as exc:  # noqa: BLE001 - a rotina não pode parar
                    logger.exception("RESULT_AFTER_CHECK_ERROR error=%s", exc)
            if stop.wait(CHECK_INTERVAL_SECONDS):
                return

    thread = threading.Thread(target=_loop, name="result-auto-sync", daemon=True)
    thread.start()
    return thread
