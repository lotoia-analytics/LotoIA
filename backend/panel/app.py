"""Servidor do painel novo: `uvicorn backend.panel.app:app`."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import AwareDatetime, BaseModel, Field

from lotoia_runtime import ensure_src_layout

ensure_src_layout()

from backend.panel import auth, money_queries, pool_queries, queries, turbo_queries  # noqa: E402
from lotoia.clients.deploy_info import build_deploy_info  # noqa: E402
from lotoia.database.contest_repository import ContestRepository  # noqa: E402
from lotoia.database.database import DEFAULT_DATABASE_PATH  # noqa: E402
from lotoia.governance.cloud_runtime_policy import enforce_cloud_runtime_policy  # noqa: E402
from lotoia.governance.lei15_core_002_sovereign import is_generation_enabled  # noqa: E402
from lotoia.ingestion.result_sync_service import ResultSyncService  # noqa: E402
from lotoia.operations.lot_checking import check_lot, check_ready_lots  # noqa: E402
from lotoia.operations.lot_creation import (  # noqa: E402
    CARD_SIZES,
    FUTURE_TARGETS,
    MAX_CARDS,
    PAST_TARGETS,
    create_lot,
    resolve_target,
)
from lotoia.operations import pools  # noqa: E402
from lotoia.operations.placed_bets import (  # noqa: E402
    bet_cost,
    ensure_placed_bets_table,
    mark_bet,
    mark_whole_lot,
)
from lotoia.operations.turbo import (  # noqa: E402
    Draw,
    create_lot as create_turbo_lot,
    ensure_turbo_tables,
    mark_turbo_bet,
    save_draws,
)
from lotoia.statistics.lot_report import chance_prize_share  # noqa: E402

logger = logging.getLogger(__name__)
WEB = Path(__file__).parent / "web"
VERSION = build_deploy_info()["git_sha"]
CONTENT_POLICY = (
    "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
)

Window = Annotated[int, Query(ge=0, le=300)]
api = APIRouter(prefix="/api", dependencies=[Depends(auth.current_user)])


class NewLot(BaseModel):
    quantity: int
    size: int
    target: int | None = None


class Bet(BaseModel):
    card: int
    placed: bool


class Card(BaseModel):
    numbers: list[int]


class NewPool(BaseModel):
    name: str
    lot: int
    quotas: int
    min_quotas: int


class PoolPerson(BaseModel):
    name: str
    phone: str
    quotas: int


class Payment(BaseModel):
    paid: bool


class NewTurboLot(BaseModel):
    quantity: int
    size: int
    draws: int = 1
    first: AwareDatetime | None = None


class TurboStake(BaseModel):
    stake: int | None


class TurboDrawRead(BaseModel):
    number: int
    scheduled_at: AwareDatetime
    numbers: list[int]


class TurboReading(BaseModel):
    draws: list[TurboDrawRead] = Field(max_length=300)


@api.get("/home")
def home() -> dict[str, Any]:
    return queries.home_view()


@api.get("/generation")
def generation() -> dict[str, Any]:
    upcoming = resolve_target(None)
    return {
        "enabled": is_generation_enabled(),
        "target": upcoming,
        "first_target": max(1, upcoming - 1 - PAST_TARGETS),
        "last_target": upcoming - 1 + FUTURE_TARGETS,
        "max_cards": MAX_CARDS,
        "sizes": [
            {"size": size, "chance": chance_prize_share(size), "price": bet_cost(size)}
            for size in CARD_SIZES
        ],
        "memory": queries.memory_view(),
    }


@api.get("/lots")
def lots() -> list[dict[str, Any]]:
    return queries.lots_view()


@api.post("/lots")
def new_lot(order: NewLot) -> dict[str, Any]:
    lot = create_lot(quantity=order.quantity, card_size=order.size, target_contest=order.target)
    return {**queries.lot_view(lot.lot_id), "repeated_removed": lot.repeated_removed}


@api.get("/lots/{lot_id}")
def lot(lot_id: int) -> dict[str, Any]:
    return queries.lot_view(lot_id)


@api.post("/lots/{lot_id}/check")
def check(lot_id: int) -> dict[str, Any]:
    check_lot(lot_id)
    return queries.lot_view(lot_id)


@api.post("/lots/{lot_id}/bets")
def bet(lot_id: int, order: Bet) -> dict[str, Any]:
    """Anota que o cartão foi apostado no app da Caixa; não faz a aposta."""
    mark_bet(lot_id, order.card, placed=order.placed, db_path=queries.DB)
    return queries.bets_view(lot_id)


@api.get("/money")
def money() -> dict[str, Any]:
    return money_queries.caixa_view()


@api.get("/pools")
def all_pools() -> dict[str, Any]:
    return pool_queries.pools_view()


@api.post("/pools")
def new_pool(order: NewPool) -> dict[str, Any]:
    pool_id = pools.create_pool(
        name=order.name,
        lot_id=order.lot,
        quotas=order.quotas,
        min_quotas=order.min_quotas,
        db_path=queries.DB,
    )
    return pool_queries.pool_view(pool_id)


@api.get("/pools/{pool_id}")
def pool(pool_id: int) -> dict[str, Any]:
    return pool_queries.pool_view(pool_id)


@api.post("/pools/{pool_id}/delete")
def delete_pool(pool_id: int) -> dict[str, bool]:
    pools.delete_pool(pool_id, db_path=queries.DB)
    return {"deleted": True}


@api.post("/pools/{pool_id}/members")
def new_member(pool_id: int, person: PoolPerson) -> dict[str, Any]:
    pools.add_member(pool_id, **person.model_dump(), db_path=queries.DB)
    return pool_queries.pool_view(pool_id)


@api.post("/pools/{pool_id}/members/{member_id}")
def change_member(pool_id: int, member_id: int, person: PoolPerson) -> dict[str, Any]:
    pools.update_member(pool_id, member_id, **person.model_dump(), db_path=queries.DB)
    return pool_queries.pool_view(pool_id)


@api.post("/pools/{pool_id}/members/{member_id}/paid")
def member_paid(pool_id: int, member_id: int, payment: Payment) -> dict[str, Any]:
    pools.set_paid(pool_id, member_id, paid=payment.paid, db_path=queries.DB)
    return pool_queries.pool_view(pool_id)


@api.post("/pools/{pool_id}/members/{member_id}/remove")
def remove_member(pool_id: int, member_id: int) -> dict[str, Any]:
    pools.remove_member(pool_id, member_id, db_path=queries.DB)
    return pool_queries.pool_view(pool_id)


@api.post("/pools/{pool_id}/placed")
def pool_placed(pool_id: int) -> dict[str, Any]:
    """Anota que todos os cartões do bolão foram apostados; não faz a aposta."""
    mark_whole_lot(pool_queries.pool_view(pool_id)["lot"], db_path=queries.DB)
    return pool_queries.pool_view(pool_id)


@api.post("/pools/{pool_id}/send")
def send_pool(pool_id: int) -> dict[str, Any]:
    """Fecha as cotas e põe na fila; quem envia é o serviço do WhatsApp."""
    pools.close_pool(pool_id, db_path=queries.DB)
    return pool_queries.pool_view(pool_id)


@api.post("/pools/{pool_id}/retry")
def retry_pool(pool_id: int) -> dict[str, Any]:
    pools.retry_failed(pool_id, db_path=queries.DB)
    return pool_queries.pool_view(pool_id)


@api.post("/sync")
def sync() -> dict[str, Any]:
    """Busca o resultado oficial mais recente, sem esperar a rotina automática."""
    repository = ContestRepository(DEFAULT_DATABASE_PATH)
    before = int(repository.get_last_contest() or 0)
    summary = ResultSyncService(repository=repository).sync_latest()
    if summary.commit_state != "ok":
        logger.warning("PANEL_SYNC_FAILED error=%s", summary.error_message)
        raise ValueError("A Caixa não respondeu agora. Tente de novo em alguns minutos.")
    repository.sync_official_history_from_imported_contests()
    after = int(repository.get_last_contest() or 0)
    return {"latest": after, "new": max(0, after - before), "checked": check_ready_lots()}


def query_routes(lottery: queries.Lottery) -> APIRouter:
    """As mesmas consultas para os concursos da Caixa e para os sorteios da Lotofácil Turbo."""
    routes = APIRouter()

    @routes.get("/contests/recent")
    def recent(window: Annotated[int, Query(ge=1, le=300)] = 20) -> list[dict[str, Any]]:
        return queries.recent_view(window, lottery)

    @routes.get("/contests/latest")
    def latest_contest() -> dict[str, Any]:
        return queries.contest_view(None, lottery)

    @routes.get("/contests/{contest}")
    def contest(contest: int) -> dict[str, Any]:
        return queries.contest_view(contest, lottery)

    @routes.get("/numbers")
    def numbers(window: Window = 50) -> dict[str, Any]:
        return queries.numbers_view(window, lottery)

    @routes.get("/moves")
    def moves(window: Annotated[int, Query(ge=1, le=300)] = 20) -> dict[str, Any]:
        return queries.moves_view(window, lottery)

    @routes.get("/patterns")
    def patterns(key: str, window: Window = 100) -> dict[str, Any]:
        return queries.patterns_view(key, window, lottery)

    @routes.get("/lines")
    def lines(window: Window = 100) -> dict[str, Any]:
        return queries.lines_view(window, lottery)

    @routes.get("/positions")
    def positions(window: Window = 100) -> dict[str, Any]:
        return queries.positions_view(window, lottery)

    @routes.get("/board")
    def board() -> list[dict[str, Any]]:
        return queries.board_view(lottery)

    @routes.post("/card")
    def card(body: Card) -> dict[str, Any]:
        return queries.card_view(body.numbers, lottery)

    return routes


api.include_router(query_routes(queries.CAIXA))
api.include_router(query_routes(turbo_queries.TURBO), prefix="/turbo")


@api.get("/prices")
def prices() -> dict[str, Any]:
    return queries.prices_view()


@api.get("/turbo/prices")
def turbo_prices() -> dict[str, Any]:
    return {"sizes": turbo_queries.sizes_view()}


@api.get("/coverage/lot/{lot_id}")
def lot_coverage(lot_id: int) -> dict[str, Any]:
    return queries.lot_coverage(lot_id)


@api.get("/coverage/size/{size}")
def size_coverage(size: int, spread: bool = True) -> dict[str, Any]:
    return queries.size_coverage(size, spread)


@api.get("/turbo")
def turbo_home() -> dict[str, Any]:
    return turbo_queries.home_view()


@api.get("/turbo/draws")
def turbo_draws(window: Annotated[int, Query(ge=1, le=300)] = 50) -> dict[str, Any]:
    return turbo_queries.draws_view(window)


@api.post("/turbo/draws")
def turbo_reading(reading: TurboReading) -> dict[str, int]:
    """Recebe da extensão do Chrome os sorteios que ela leu na Lotobanca."""
    read = [Draw(row.number, row.scheduled_at, tuple(row.numbers)) for row in reading.draws]
    return {"new": save_draws(read, queries.DB)}


@api.get("/turbo/lots")
def turbo_lots() -> list[dict[str, Any]]:
    return turbo_queries.lots_view()


@api.post("/turbo/lots")
def new_turbo_lot(order: NewTurboLot) -> dict[str, Any]:
    lot_id = create_turbo_lot(
        quantity=order.quantity,
        card_size=order.size,
        draws=order.draws,
        first=order.first,
        db_path=queries.DB,
    )
    return turbo_queries.lot_view(lot_id)


@api.get("/turbo/lots/{lot_id}")
def turbo_lot(lot_id: int) -> dict[str, Any]:
    return turbo_queries.lot_view(lot_id)


@api.post("/turbo/lots/{lot_id}/bet")
def turbo_bet(lot_id: int, order: TurboStake) -> dict[str, Any]:
    """Anota que o lote foi apostado na Lotobanca; não faz a aposta."""
    mark_turbo_bet(lot_id, order.stake, db_path=queries.DB)
    return turbo_queries.lot_view(lot_id)


@api.get("/turbo/money")
def turbo_money() -> dict[str, Any]:
    return money_queries.turbo_view()


@api.get("/turbo/coverage/lot/{lot_id}")
def turbo_lot_coverage(lot_id: int) -> dict[str, Any]:
    return turbo_queries.lot_coverage(lot_id)


@api.get("/turbo/coverage/size/{size}")
def turbo_size_coverage(size: int) -> dict[str, Any]:
    return turbo_queries.size_coverage(size)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    enforce_cloud_runtime_policy(DEFAULT_DATABASE_PATH)
    ensure_placed_bets_table(DEFAULT_DATABASE_PATH)
    ensure_turbo_tables(DEFAULT_DATABASE_PATH)
    pools.ensure_pool_tables(DEFAULT_DATABASE_PATH)
    yield


app = FastAPI(title="Painel LotoIA", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(auth.router)
app.include_router(api)


@app.exception_handler(queries.NotFound)
def not_found(_: Request, error: queries.NotFound) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=404)


@app.exception_handler(ValueError)
def refused(_: Request, error: ValueError) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=422)


@app.middleware("http")
async def headers(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = CONTENT_POLICY
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    # Uma aba aberta antes da publicação percebe por aqui que ficou para trás.
    response.headers["X-Panel-Version"] = VERSION
    # A tela muda a cada publicação; os dados, a cada conferência.
    response.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api") else "no-cache"
    return response


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "git_sha": VERSION}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(WEB / "index.html")


app.mount("/", StaticFiles(directory=WEB))
