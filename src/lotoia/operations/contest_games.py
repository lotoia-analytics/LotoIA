"""Jogos já guardados para um concurso, para um pedido novo não repetir nenhum."""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from pathlib import Path
from typing import Any

from lotoia.database.database import (
    DEFAULT_DATABASE_PATH,
    GeneratedGame,
    LotoiaClientGeneration,
    get_session,
)

Card = tuple[int, ...]
MAX_ROUNDS = 5


def card_of(game: Mapping[str, Any]) -> Card:
    """O cartão enviado, em ordem."""
    numbers = game.get("cartao_validado_lei15a") or game.get("numbers") or game.get("final_card_numbers") or []
    return tuple(sorted(int(number) for number in numbers))


def saved_cards(contest: int | None, db_path: Path = DEFAULT_DATABASE_PATH) -> set[Card]:
    """Jogos dos lotes do dono, do painel ou do WhatsApp. Os de clientes não têm concurso nesta tabela."""
    if contest is None:
        return set()
    with get_session(db_path) as session:
        rows = session.query(GeneratedGame.numbers).filter(GeneratedGame.target_contest == int(contest))
        return {tuple(sorted(int(number) for number in numbers or [])) for (numbers,) in rows}


def client_cards(client_id: int, contest: int | None, db_path: Path = DEFAULT_DATABASE_PATH) -> set[Card]:
    """Jogos que este cliente já recebeu para o concurso."""
    if contest is None:
        return set()
    with get_session(db_path) as session:
        rows = session.query(LotoiaClientGeneration.jogos).filter(
            LotoiaClientGeneration.client_id == int(client_id),
            LotoiaClientGeneration.concurso_alvo == int(contest),
        )
        return {card_of(game) for (games,) in rows for game in games or []}


def new_games(
    generate: Callable[[int], list[dict[str, Any]]], count: int, known: Collection[Card]
) -> list[dict[str, Any]]:
    """Pede ao gerador até ter `count` jogos fora de `known`. Nunca devolve um repetido."""
    taken, found = set(known), []
    for extra in range(MAX_ROUNDS):  # Cada nova tentativa pede um jogo a mais, para sobrar opção.
        for game in generate(count - len(found) + extra):
            card = card_of(game)
            if card not in taken and len(found) < count:
                taken.add(card)
                found.append(game)
        if len(found) == count:
            return found
    raise RuntimeError("O gerador não encontrou jogos novos para o concurso.")
