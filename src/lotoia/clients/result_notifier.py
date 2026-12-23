"""Envio automático dos acertos pelo WhatsApp, para assinante e para quem fez o teste grátis."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.exc import IntegrityError

from lotoia.clients.conference_utils import calculate_hits, extract_game_numbers, parse_official_numbers
from lotoia.clients.constants import (
    OFFICIAL_LANDING_HOST,
    SUBSCRIBE_LINE,
    TRIAL_LINK,
    TRIAL_PLAN_ID,
)
from lotoia.clients.evolution_client import EvolutionApiClient
from lotoia.database.contest_repository import ContestRepository
from lotoia.database.database import (
    DEFAULT_DATABASE_PATH,
    LotofacilOfficialHistory,
    LotoiaClient,
    LotoiaClientGeneration,
    LotoiaClientResultNotice,
    get_session,
)
from lotoia.statistics.prize_value import card_prize, format_brl, parse_contest_prizes, total_prize

logger = logging.getLogger(__name__)

SAO_PAULO = ZoneInfo("America/Sao_Paulo")
PRIZE_MIN_HITS = 11
# Pedidos mais antigos ficam de fora: evita avisos velhos e tentativas sem fim a um número inválido.
NOTICE_WINDOW = timedelta(days=7)
SEND_PAUSE_SECONDS = 2.0
# As dezenas podem sair antes dos valores: o ganhador espera até isto para receber um aviso só.
PRIZE_WAIT = timedelta(hours=1)
# Quando cada resultado foi visto. A data do banco não basta: ela muda a cada nova gravação.
_result_seen_at: dict[tuple[str, int], datetime] = {}


@dataclass(frozen=True)
class _Pending:
    client_id: int
    phone: str
    contest: int
    is_subscriber: bool


@dataclass(frozen=True)
class HitsReport:
    text: str
    # Só para quem teve prêmio: propaganda pronta para encaminhar, em mensagem separada.
    share_text: str | None = None
    prize_pending: bool = False


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _hits_label(hits: int) -> str:
    return f"{hits} acerto" if hits == 1 else f"{hits} acertos"


def build_share_text(*, contest: int, best_hits: int, prize: float | None) -> str:
    """Propaganda que o cliente premiado encaminha aos amigos, escrita como fala dele."""
    worth = [f"💰 Valor do prêmio: *{format_brl(prize)}*"] if prize is not None else []
    return "\n".join(
        [
            f"🍀 Meus jogos da *LotoIA* fizeram *{_hits_label(best_hits)}* na Lotofácil, "
            f"no concurso {contest}! 🏆",
            *worth,
            "",
            "A LotoIA estuda todos os concursos da Lotofácil e manda os jogos prontos no WhatsApp. "
            "Quando sai o resultado, ela confere e avisa os acertos.",
            "",
            "🎁 Teste grátis por 1 dia, sem cartão:",
            TRIAL_LINK,
            "",
            f"Conheça: {OFFICIAL_LANDING_HOST}",
            "_Loteria é sorte: resultados passados não garantem prêmios. Para maiores de 18 anos._",
        ]
    )


def build_hits_report(
    *, client_id: int, contest: int, db_path: Path = DEFAULT_DATABASE_PATH
) -> HitsReport | None:
    """Acertos de todos os jogos do cliente no concurso; None sem resultado oficial ou sem jogos."""
    official = ContestRepository(db_path).get_official_history_contest(int(contest))
    numbers = parse_official_numbers(official or {})
    if len(numbers) != 15:
        return None
    with get_session(db_path) as session:
        orders = [
            (_as_utc(row.created_at).astimezone(SAO_PAULO), [extract_game_numbers(dict(g)) for g in row.jogos or []])
            for row in session.query(LotoiaClientGeneration)
            .filter(
                LotoiaClientGeneration.client_id == int(client_id),
                LotoiaClientGeneration.concurso_alvo == int(contest),
                LotoiaClientGeneration.channel == "whatsapp",
            )
            .order_by(LotoiaClientGeneration.created_at, LotoiaClientGeneration.id)
            .all()
        ]
    prizes = parse_contest_prizes((official or {}).get("metadata_json"))
    hits_by_order = [
        (when, [(len(game), calculate_hits(game, numbers)) for game in games]) for when, games in orders if games
    ]
    all_hits = [hits for _, order_hits in hits_by_order for _, hits in order_hits]
    if not all_hits:
        return None

    date = str((official or {}).get("data") or "")
    lines = [
        f"📊 *Saiu o resultado do concurso {int(contest)}*" + (f" ({date})" if date else ""),
        "",
        "Dezenas sorteadas:",
        " ".join(f"{number:02d}" for number in numbers),
        "",
        "*Seus acertos:*",
    ]
    won: list[float | None] = []
    for when, order_hits in hits_by_order:
        # Cada pedido chegou ao cliente numerado a partir do Jogo 01.
        if len(hits_by_order) > 1:
            lines.append(f"Pedido de {when:%d/%m às %H:%M}")
        for index, (size, hits) in enumerate(order_hits, start=1):
            line = f"Jogo {index:02d}: {_hits_label(hits)}"
            if hits >= PRIZE_MIN_HITS:
                prize = card_prize(size, hits, prizes)
                won.append(prize)
                line += " 🏆" + (f" {format_brl(prize)}" if prize is not None else "")
            lines.append(line)
    lines.append("")

    best = max(all_hits)
    if not won:
        lines.append(f"Seu melhor jogo fez {_hits_label(best)}. O prêmio começa em {PRIZE_MIN_HITS}.")
        lines.append("Não foi dessa vez, mas não desanime: cada concurso é uma nova chance! 💪")
        return HitsReport("\n".join(lines))

    count = "1 jogo premiado" if len(won) == 1 else f"{len(won)} jogos premiados"
    prize = total_prize(won)
    lines.append(f"🎉 *Parabéns!* Você teve {count}, e o melhor fez {_hits_label(best)}!")
    if prize is None:
        lines.append("💰 O valor do prêmio ainda não foi divulgado.")
    else:
        lines.append(f"💰 *Valor do prêmio: {format_brl(prize)}*")
    lines.append("Se você apostou, confira o prêmio na lotérica ou no app Loterias Caixa.")
    lines.append("")
    lines.append("📲 Conte aos amigos: é só encaminhar a próxima mensagem.")
    return HitsReport(
        "\n".join(lines),
        build_share_text(contest=int(contest), best_hits=best, prize=prize),
        prize_pending=prize is None,
    )


def waits_for_prize(report: HitsReport, contest: int, *, db_path: Path, now: datetime) -> bool:
    """Segura o aviso do ganhador enquanto o valor não sai, por até PRIZE_WAIT desde o resultado."""
    if not report.prize_pending:
        return False
    key = (str(db_path), int(contest))
    if key not in _result_seen_at:
        with get_session(db_path) as session:
            row = session.get(LotofacilOfficialHistory, int(contest))
            _result_seen_at[key] = min(now, _as_utc(row.imported_at)) if row else now
    return now - _result_seen_at[key] < PRIZE_WAIT


def send_report(client: Any, phone: str, message: str, share_text: str | None) -> bool:
    """Envia o aviso e, se houver, o texto para encaminhar. Só o aviso decide se deu certo."""
    if not client.send_text(phone, message):
        return False
    if share_text and not client.send_text(phone, share_text):
        logger.warning("RESULT_SHARE_TEXT_FAILED")
    return True


def _call_to_action(*, is_subscriber: bool) -> str:
    if is_subscriber:
        return "🍀 Tente a sorte novamente! Mande um *oi* aqui e peça seus jogos para o próximo concurso."
    return f"🍀 Continue jogando com a LotoIA, com até 30 jogos por dia. {SUBSCRIBE_LINE}"


def claim_notice(client_id: int, contest: int, *, db_path: Path = DEFAULT_DATABASE_PATH) -> bool:
    """Reserva o aviso antes do envio: cada cliente recebe cada concurso uma vez só."""
    with get_session(db_path) as session:
        session.add(LotoiaClientResultNotice(client_id=int(client_id), contest_number=int(contest)))
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            return False
    return True


def release_notice(client_id: int, contest: int, *, db_path: Path = DEFAULT_DATABASE_PATH) -> None:
    """Desfaz a reserva de um envio que falhou, para tentar de novo na próxima volta."""
    with get_session(db_path) as session:
        session.query(LotoiaClientResultNotice).filter(
            LotoiaClientResultNotice.client_id == int(client_id),
            LotoiaClientResultNotice.contest_number == int(contest),
        ).delete()
        session.commit()


def _pending_notices(db_path: Path, *, now: datetime) -> list[_Pending]:
    latest = ContestRepository(db_path).get_official_history_max_contest() or 0
    with get_session(db_path) as session:
        rows = (
            session.query(LotoiaClient, LotoiaClientGeneration.phone, LotoiaClientGeneration.concurso_alvo)
            .join(LotoiaClientGeneration, LotoiaClientGeneration.client_id == LotoiaClient.id)
            .outerjoin(
                LotoiaClientResultNotice,
                (LotoiaClientResultNotice.client_id == LotoiaClient.id)
                & (LotoiaClientResultNotice.contest_number == LotoiaClientGeneration.concurso_alvo),
            )
            .filter(
                LotoiaClientGeneration.channel == "whatsapp",
                LotoiaClientGeneration.concurso_alvo <= int(latest),
                LotoiaClientGeneration.created_at >= now - NOTICE_WINDOW,
                LotoiaClientResultNotice.id.is_(None),
            )
            .order_by(LotoiaClientGeneration.id)
            .all()
        )
        pending: dict[tuple[int, int], _Pending] = {}
        for client, phone, contest in rows:
            is_trial = client.plan == TRIAL_PLAN_ID
            is_active = client.status == "ativo"
            if is_trial and not is_active:
                continue  # O encerramento do teste já mandou os acertos.
            pending[(int(client.id), int(contest))] = _Pending(
                client_id=int(client.id),
                phone=str(phone),
                contest=int(contest),
                is_subscriber=not is_trial and is_active and _as_utc(client.data_expiracao) > now,
            )
    return list(pending.values())


def notify_contest_results(
    *,
    db_path: Path = DEFAULT_DATABASE_PATH,
    evolution_client: EvolutionApiClient | None = None,
    now: datetime | None = None,
) -> dict[str, int]:
    """Envia os acertos de cada concurso já conferível a quem recebeu jogos e ainda não foi avisado."""
    summary = {"sent": 0, "failed": 0}
    client: Any = evolution_client or EvolutionApiClient()
    current = now or datetime.now(UTC)
    for item in _pending_notices(db_path, now=current):
        report = build_hits_report(client_id=item.client_id, contest=item.contest, db_path=db_path)
        if report is None or waits_for_prize(report, item.contest, db_path=db_path, now=current):
            continue
        if not claim_notice(item.client_id, item.contest, db_path=db_path):
            continue
        if summary["sent"] or summary["failed"]:
            time.sleep(SEND_PAUSE_SECONDS)
        message = f"{report.text}\n\n{_call_to_action(is_subscriber=item.is_subscriber)}"
        if send_report(client, item.phone, message, report.share_text):
            summary["sent"] += 1
        else:
            release_notice(item.client_id, item.contest, db_path=db_path)
            summary["failed"] += 1
    if any(summary.values()):
        logger.info("RESULT_NOTICES %s", summary)
    return summary
