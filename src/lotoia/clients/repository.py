from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError

from lotoia.clients.constants import DAILY_LIMIT, PLANS, TRIAL_GAMES_TOTAL, TRIAL_PLAN_ID
from lotoia.clients.local_day import local_date, local_today
from lotoia.clients.plan_entitlements import enrich_client_entitlements, resolve_plan_for_activation, subscription_duration_days
from lotoia.database.database import (
    DEFAULT_DATABASE_PATH,
    LotoiaClient,
    LotoiaClientConferenceResult,
    LotoiaClientDailyUsage,
    LotoiaClientGeneration,
    LotoiaClientPayment,
    create_database,
    get_session,
)
from lotoia.clients.phone_utils import canonical_brazil_phone, phone_lookup_candidates
from lotoia.public.services import normalize_whatsapp


def _model_to_dict(model: Any) -> dict[str, Any]:
    return {column.name: getattr(model, column.name) for column in model.__table__.columns}


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


class DuplicatePaymentError(RuntimeError):
    """O pagamento já liberou o plano antes."""


class ClientRepository:
    def __init__(self, db_path: Path = DEFAULT_DATABASE_PATH) -> None:
        self.db_path = db_path
        create_database(db_path)

    def get_by_phone(self, phone: str) -> dict[str, Any] | None:
        with get_session(self.db_path) as session:
            for candidate in phone_lookup_candidates(phone):
                row = session.query(LotoiaClient).filter(LotoiaClient.phone == candidate).one_or_none()
                if row is not None:
                    return _model_to_dict(row)
        return None

    def get_by_messenger_psid(self, psid: str) -> dict[str, Any] | None:
        normalized_psid = str(psid or "").strip()
        if not normalized_psid:
            return None
        with get_session(self.db_path) as session:
            row = (
                session.query(LotoiaClient)
                .filter(LotoiaClient.messenger_psid == normalized_psid)
                .one_or_none()
            )
            return _model_to_dict(row) if row is not None else None

    @staticmethod
    def messenger_phone(psid: str) -> str:
        return f"m:{str(psid).strip()}"

    def activate_messenger_client(
        self,
        *,
        psid: str,
        plan: str,
        valor_pago: float,
        name: str = "",
        duration_days: int = 30,
    ) -> dict[str, Any]:
        normalized_psid = str(psid or "").strip()
        if not normalized_psid:
            raise ValueError("PSID Messenger inválido.")
        client = self.activate_client(
            phone=self.messenger_phone(normalized_psid),
            plan=plan,
            valor_pago=valor_pago,
            name=name,
            duration_days=duration_days,
            messenger_psid=normalized_psid,
            channel="messenger",
        )
        return client

    def activate_client(
        self,
        *,
        phone: str,
        plan: str,
        valor_pago: float,
        name: str = "",
        duration_days: int = 30,
        messenger_psid: str | None = None,
        channel: str = "whatsapp",
        payment_id: str = "",
    ) -> dict[str, Any]:
        """Com `payment_id`, o pagamento e o plano são gravados juntos: ou os dois, ou nenhum."""
        normalized_phone = str(phone or "").strip()
        if not normalized_phone.startswith("m:"):
            normalized_phone = canonical_brazil_phone(phone)
        plan_key = resolve_plan_for_activation(plan)
        existing_client = self.get_by_phone(normalized_phone)
        if existing_client:
            # O mesmo celular pode ter sido gravado com ou sem o nono dígito.
            normalized_phone = str(existing_client["phone"])
        if plan_key not in PLANS:
            raise ValueError(f"Plano inválido: {plan}")
        plan_config = PLANS[plan_key]
        now = datetime.now(UTC)
        resolved_duration = int(duration_days) if int(duration_days) > 0 else subscription_duration_days(plan_key)
        expiration = now + timedelta(days=resolved_duration)
        values = {
            "phone": normalized_phone,
            "name": str(name or "").strip(),
            "plan": plan_key,
            "formato_maximo": int(plan_config["formato_max"]),
            "valor_pago": float(valor_pago),
            "data_inicio": now,
            "data_expiracao": expiration,
            "status": "ativo",
            "created_at": now,
            "messenger_psid": str(messenger_psid).strip() if messenger_psid else None,
            "channel": str(channel or "whatsapp").strip().lower(),
        }
        with get_session(self.db_path) as session:
            if payment_id:
                session.add(LotoiaClientPayment(payment_id=payment_id))
                try:
                    session.flush()
                except IntegrityError:
                    raise DuplicatePaymentError(payment_id) from None
            previous = (
                session.query(LotoiaClient).filter(LotoiaClient.phone == normalized_phone).one_or_none()
            )
            if previous is not None and previous.plan == plan_key:
                # Renovação mensal: não repete a fase inicial de 7 dias nem perde dias já pagos.
                values["data_inicio"] = _as_utc(previous.data_inicio)
                paid_until = _as_utc(previous.data_expiracao)
                if previous.status == "ativo" and paid_until > now:
                    values["data_expiracao"] = paid_until + timedelta(days=resolved_duration)
            backend = session.bind.dialect.name if session.bind is not None else "sqlite"
            if backend == "postgresql":
                stmt = pg_insert(LotoiaClient).values(**values)
                stmt = stmt.on_conflict_do_update(
                    index_elements=[LotoiaClient.phone],
                    set_={
                        "name": stmt.excluded.name,
                        "plan": stmt.excluded.plan,
                        "formato_maximo": stmt.excluded.formato_maximo,
                        "valor_pago": stmt.excluded.valor_pago,
                        "data_inicio": stmt.excluded.data_inicio,
                        "data_expiracao": stmt.excluded.data_expiracao,
                        "status": stmt.excluded.status,
                        "messenger_psid": stmt.excluded.messenger_psid,
                        "channel": stmt.excluded.channel,
                    },
                )
                session.execute(stmt)
            else:
                existing = session.query(LotoiaClient).filter(LotoiaClient.phone == normalized_phone).one_or_none()
                if existing is None:
                    session.add(LotoiaClient(**values))
                else:
                    existing.name = values["name"]
                    existing.plan = values["plan"]
                    existing.formato_maximo = values["formato_maximo"]
                    existing.valor_pago = values["valor_pago"]
                    existing.data_inicio = values["data_inicio"]
                    existing.data_expiracao = values["data_expiracao"]
                    existing.status = values["status"]
                    existing.messenger_psid = values["messenger_psid"]
                    existing.channel = values["channel"]
            session.commit()
            row = session.query(LotoiaClient).filter(LotoiaClient.phone == normalized_phone).one()
            session.refresh(row)
            return _model_to_dict(row)

    def get_remaining_games(self, client: dict[str, Any]) -> int:
        """Saldo do dia; no teste grátis, o saldo do teste inteiro."""
        if str(client.get("plan") or "") != TRIAL_PLAN_ID:
            return max(DAILY_LIMIT - self.get_daily_jogos_count(int(client["id"])), 0)
        with get_session(self.db_path) as session:
            used = (
                session.query(func.coalesce(func.sum(LotoiaClientGeneration.quantidade), 0))
                .filter(LotoiaClientGeneration.client_id == int(client["id"]))
                .scalar()
            )
        return max(TRIAL_GAMES_TOTAL - int(used or 0), 0)

    def get_daily_jogos_count(self, client_id: int, *, usage_date: date | None = None) -> int:
        target_date = usage_date or local_today()
        with get_session(self.db_path) as session:
            row = (
                session.query(LotoiaClientDailyUsage)
                .filter(
                    LotoiaClientDailyUsage.client_id == int(client_id),
                    LotoiaClientDailyUsage.usage_date == target_date,
                )
                .one_or_none()
            )
            return int(row.jogos_count if row else 0)

    def increment_daily_usage(self, client_id: int, *, quantidade: int) -> dict[str, Any]:
        target_date = local_today()
        with get_session(self.db_path) as session:
            row = (
                session.query(LotoiaClientDailyUsage)
                .filter(
                    LotoiaClientDailyUsage.client_id == int(client_id),
                    LotoiaClientDailyUsage.usage_date == target_date,
                )
                .one_or_none()
            )
            if row is None:
                row = LotoiaClientDailyUsage(
                    client_id=int(client_id),
                    usage_date=target_date,
                    geracoes_count=1,
                    jogos_count=int(quantidade),
                )
                session.add(row)
            else:
                row.geracoes_count = int(row.geracoes_count or 0) + 1
                row.jogos_count = int(row.jogos_count or 0) + int(quantidade)
            session.commit()
            session.refresh(row)
            return _model_to_dict(row)

    def log_client_generation(
        self,
        *,
        client_id: int,
        phone: str,
        formato: int,
        quantidade: int,
        jogos: list[dict[str, Any]],
        generation_event_id: int | None = None,
        concurso_alvo: int | None = None,
        channel: str = "whatsapp",
    ) -> dict[str, Any]:
        with get_session(self.db_path) as session:
            stored_phone = str(phone or "").strip()
            if stored_phone.startswith("m:"):
                normalized_phone = stored_phone
            else:
                normalized_phone = normalize_whatsapp(phone)
            row = LotoiaClientGeneration(
                client_id=int(client_id),
                phone=normalized_phone,
                formato=int(formato),
                quantidade=int(quantidade),
                jogos=list(jogos),
                generation_event_id=generation_event_id,
                concurso_alvo=int(concurso_alvo) if concurso_alvo is not None else None,
                channel=str(channel or "whatsapp").strip().lower(),
            )
            session.add(row)
            session.commit()
            session.refresh(row)
            return _model_to_dict(row)

    def list_clients_with_stats(
        self,
        *,
        status_filter: str = "todos",
        plan_filter: str = "todos",
        channel_filter: str = "todos",
    ) -> list[dict[str, Any]]:
        today = local_today()
        with get_session(self.db_path) as session:
            stats_by_client: dict[int, dict[str, Any]] = {}
            for client_id, total_geracoes, total_jogos, ultima_geracao in session.query(
                LotoiaClientGeneration.client_id,
                func.count(LotoiaClientGeneration.id),
                func.coalesce(func.sum(LotoiaClientGeneration.quantidade), 0),
                func.max(LotoiaClientGeneration.created_at),
            ).group_by(LotoiaClientGeneration.client_id):
                stats_by_client[int(client_id)] = {
                    "total_geracoes": int(total_geracoes or 0),
                    "total_jogos": int(total_jogos or 0),
                    "ultima_geracao": ultima_geracao,
                }

            client_query = session.query(LotoiaClient).order_by(LotoiaClient.created_at.desc())
            if plan_filter != "todos":
                client_query = client_query.filter(LotoiaClient.plan == plan_filter)
            if channel_filter != "todos":
                client_query = client_query.filter(LotoiaClient.channel == channel_filter)

            rows: list[dict[str, Any]] = []
            for client in client_query.all():
                expiration_day = local_date(client.data_expiracao)
                dias_restantes = max((expiration_day - today).days, 0)
                effective_status = "ativo" if client.status == "ativo" and expiration_day >= today else "expirado"
                if status_filter != "todos" and effective_status != status_filter:
                    continue
                stats = stats_by_client.get(int(client.id), {})
                rows.append(
                    {
                        "id": int(client.id),
                        "nome": str(client.name or ""),
                        "phone": str(client.phone or ""),
                        "messenger_psid": str(client.messenger_psid or ""),
                        "channel": str(client.channel or "whatsapp"),
                        "plano": str(client.plan or ""),
                        "formato_maximo": int(client.formato_maximo or 15),
                        "status": effective_status,
                        "data_inicio": client.data_inicio,
                        "data_expiracao": client.data_expiracao,
                        "dias_restantes": dias_restantes,
                        "total_geracoes": int(stats.get("total_geracoes", 0) or 0),
                        "total_jogos": int(stats.get("total_jogos", 0) or 0),
                        "ultima_geracao": stats.get("ultima_geracao"),
                    }
                )
            return rows

    def get_client_generations(self, client_id: int) -> list[dict[str, Any]]:
        with get_session(self.db_path) as session:
            rows = (
                session.query(LotoiaClientGeneration)
                .filter(LotoiaClientGeneration.client_id == int(client_id))
                .order_by(LotoiaClientGeneration.created_at.desc())
                .all()
            )
            return [_model_to_dict(row) for row in rows]

    def list_whatsapp_generations(self, *, limit: int = 200) -> list[dict[str, Any]]:
        with get_session(self.db_path) as session:
            rows = (
                session.query(LotoiaClientGeneration, LotoiaClient)
                .join(LotoiaClient, LotoiaClient.id == LotoiaClientGeneration.client_id)
                .order_by(LotoiaClientGeneration.created_at.desc())
                .limit(max(1, int(limit)))
                .all()
            )
            payload: list[dict[str, Any]] = []
            for generation, client in rows:
                item = _model_to_dict(generation)
                item["cliente_nome"] = str(client.name or "")
                item["cliente_plano"] = str(client.plan or "")
                payload.append(item)
            return payload

    def get_client_conference_results(self, client_id: int) -> list[dict[str, Any]]:
        with get_session(self.db_path) as session:
            rows = (
                session.query(LotoiaClientConferenceResult)
                .filter(LotoiaClientConferenceResult.client_id == int(client_id))
                .order_by(
                    LotoiaClientConferenceResult.contest_number.desc(),
                    LotoiaClientConferenceResult.game_index.asc(),
                )
                .all()
            )
            return [_model_to_dict(row) for row in rows]

    def client_contest_already_conferenced(self, *, client_id: int, contest_number: int) -> bool:
        with get_session(self.db_path) as session:
            exists = (
                session.query(LotoiaClientConferenceResult.id)
                .filter(
                    LotoiaClientConferenceResult.client_id == int(client_id),
                    LotoiaClientConferenceResult.contest_number == int(contest_number),
                )
                .first()
            )
            return exists is not None

    def get_last_generation_contest(self, client_id: int) -> int | None:
        with get_session(self.db_path) as session:
            row = (
                session.query(LotoiaClientGeneration.concurso_alvo)
                .filter(
                    LotoiaClientGeneration.client_id == int(client_id),
                    LotoiaClientGeneration.concurso_alvo.isnot(None),
                )
                .order_by(
                    LotoiaClientGeneration.created_at.desc(),
                    LotoiaClientGeneration.id.desc(),
                )
                .first()
            )
            if row is None or row[0] is None:
                return None
            return int(row[0])

    def get_client_status_by_psid(self, psid: str) -> dict[str, Any] | None:
        client = self.get_by_messenger_psid(psid)
        if not client:
            return None
        jogos_hoje = self.get_daily_jogos_count(int(client["id"]))
        expiration = client.get("data_expiracao")
        dias_restantes = 0
        if isinstance(expiration, datetime):
            dias_restantes = max((local_date(expiration) - local_today()).days, 0)
        saldo_hoje = max(DAILY_LIMIT - jogos_hoje, 0)
        return enrich_client_entitlements(
            {
                **client,
                "jogos_hoje": jogos_hoje,
                "saldo_hoje": saldo_hoje,
                "dias_restantes": dias_restantes,
            }
        )

    def get_client_status(self, phone: str) -> dict[str, Any] | None:
        client = self.get_by_phone(phone)
        if not client:
            return None
        jogos_hoje = self.get_daily_jogos_count(int(client["id"]))
        expiration = client.get("data_expiracao")
        dias_restantes = 0
        if isinstance(expiration, datetime):
            dias_restantes = max((local_date(expiration) - local_today()).days, 0)
        return enrich_client_entitlements(
            {
                "name": str(client.get("name", "") or ""),
                "plan": str(client.get("plan", "") or ""),
                "formato_maximo": int(client.get("formato_maximo", 15) or 15),
                "data_expiracao": expiration.isoformat() if isinstance(expiration, datetime) else str(expiration or ""),
                "dias_restantes": dias_restantes,
                "jogos_hoje": jogos_hoje,
                "saldo_hoje": self.get_remaining_games(client),
                "status": str(client.get("status", "") or ""),
                "data_inicio": client.get("data_inicio"),
            }
        )
