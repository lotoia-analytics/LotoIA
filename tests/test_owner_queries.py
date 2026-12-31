"""Consultas do dono pelo WhatsApp: só para ele, com o Gemini lendo e o banco respondendo."""

from __future__ import annotations

import json
from collections import Counter
from datetime import UTC, datetime
from itertools import combinations
from pathlib import Path
from random import Random
from typing import Any
from uuid import uuid4

import pytest

from lotoia.clients import game_questions, gemini_reader, group_questions, owner_queries
from lotoia.clients.gemini_reader import GeminiError, read_question, safe_text
from lotoia.clients.repository import ClientRepository
from lotoia.clients.subscription import STATE_NAME
from lotoia.clients.whatsapp_service import process_whatsapp_webhook
from lotoia.clients.whatsapp_state_repository import WhatsAppStateRepository
from lotoia.database.database import LotofacilOfficialHistory, OwnerQuestion, create_database, get_session
from lotoia.models.draw import Draw
from lotoia.operations.contest_games import new_games
from lotoia.operations.lot_cards import load_latest_checks, load_lot_cards
from lotoia.operations.lot_checking import check_ready_lots
from lotoia.statistics.frequency_cards import frequency_cards
from lotoia.statistics.number_groups import rank_groups

OWNER, OWNER_SHORT, STRANGER = "5566992358330", "556692358330", "5511988887777"
LOW, HIGH = range(1, 16), range(11, 26)


@pytest.fixture(autouse=True)
def _clean(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(owner_queries, "_last_question", None)
    monkeypatch.setattr(owner_queries, "_last_cards", None)
    monkeypatch.setattr(owner_queries, "_last_base", "")
    monkeypatch.setattr(gemini_reader.time, "sleep", lambda _: None)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    """Quatro concursos: 1 a 15 nos três primeiros, 11 a 25 no último."""
    path = tmp_path / "lotoia.db"
    create_database(path)
    with get_session(path) as session:
        for contest, numbers in enumerate([LOW, LOW, LOW, HIGH], start=3001):
            session.add(
                LotofacilOfficialHistory(
                    contest_number=contest,
                    draw_date=f"{contest - 3000:02d}/12/2026",
                    numbers=",".join(f"{n:02d}" for n in numbers),
                    numbers_signature=str(contest),
                )
            )
        session.commit()
    return path


def _send(db_path: Path, phone: str, text: str) -> dict[str, Any]:
    return process_whatsapp_webhook(
        {
            "data": {
                "key": {"remoteJid": f"{phone}@s.whatsapp.net", "fromMe": False, "id": uuid4().hex},
                "message": {"conversation": text},
            }
        },
        db_path=db_path,
    )


def _ask(db_path: Path, **request: Any) -> str:
    return owner_queries.build_answer(request, db_path=db_path)


class _Google:
    def __init__(self, *answers: tuple[int, Any]) -> None:
        self.answers, self.calls = list(answers), []

    def post(self, url: str, **kwargs: Any) -> Any:
        self.calls.append((url, kwargs))
        status, found = self.answers.pop(0)
        payload = {"candidates": [{"content": {"parts": [{"text": json.dumps(found)}]}}]}
        return type("R", (), {"status_code": status, "text": "", "json": lambda _: payload})()


# --- Quem pode perguntar ---------------------------------------------------------


@pytest.mark.parametrize("phone", [OWNER, OWNER_SHORT])
def test_owner_question_is_answered_even_with_a_trial(
    db_path: Path, phone: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    ClientRepository(db_path).activate_client(phone=OWNER, plan="completo", valor_pago=9.9, name="K")
    monkeypatch.setattr("lotoia.clients.whatsapp_service.answer_owner", lambda text, **_: f"li: {text}")
    question = "me traga nos últimos 1000 concursos as dezenas que menos saiu"
    assert _send(db_path, phone, question)["message"] == f"li: {question}"


def test_other_numbers_never_reach_google(db_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("lotoia.clients.whatsapp_service.answer_owner", lambda *_, **__: pytest.fail("vazou"))
    ClientRepository(db_path).activate_client(phone=STRANGER, plan="completo", valor_pago=9.9, name="A")
    assert _send(db_path, STRANGER, "quais dezenas menos saíram?")["status"] == "menu"
    assert _send(db_path, "5511977776666", "quais dezenas menos saíram?")["status"] == "prompt"


def _logged(db_path: Path) -> list[tuple[str, str]]:
    with get_session(db_path) as session:
        return [(row.question, row.answer) for row in session.query(OwnerQuestion).order_by(OwnerQuestion.id)]


def test_owner_question_and_answer_are_saved(db_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("lotoia.clients.whatsapp_service.answer_owner", lambda *_, **__: "linha 1\nlinha 2")
    _send(db_path, OWNER, "quantas vezes saiu a 13? cpf 123.456.789-09")
    assert _logged(db_path) == [("quantas vezes saiu a 13? cpf #", "linha 1\nlinha 2")]


def test_clients_and_owner_commands_are_not_saved(db_path: Path) -> None:
    ClientRepository(db_path).activate_client(phone=STRANGER, plan="completo", valor_pago=9.9, name="A")
    for phone in (STRANGER, "5511977776666"):
        _send(db_path, phone, "quais dezenas menos saíram?")
    _send(db_path, OWNER, "olá")
    assert _logged(db_path) == []


def test_answer_arrives_even_when_it_cannot_be_saved(db_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_: Any, **__: Any) -> None:
        raise RuntimeError("banco fora")

    monkeypatch.setattr("lotoia.clients.whatsapp_service.answer_owner", lambda *_, **__: "certo")
    monkeypatch.setattr("lotoia.clients.owner_question_log.get_session", broken)
    assert _send(db_path, OWNER, "quantas vezes saiu a 13?")["message"] == "certo"


@pytest.mark.parametrize(
    "text", ["TESTE", "*teste*", "ASSINAR", "olá", "RESULTADO", "resultado 3001", "3001", "10", "5 jogos", "2x15d", "paguei"]
)
def test_owner_commands_keep_the_usual_path(text: str) -> None:
    assert owner_queries.is_bot_command(text)


@pytest.mark.parametrize(
    "text",
    [
        "faça um jogo de 15 dezenas baseado nos números que mais saem",
        "3 jogos com as mais atrasadas",
        "resultado do último concurso",
        "e nos últimos 50?",
    ],
)
def test_owner_questions_are_not_commands(text: str) -> None:
    assert not owner_queries.is_bot_command(text)


def test_question_closes_a_pending_result_request(db_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ClientRepository(db_path).activate_client(phone=OWNER, plan="completo", valor_pago=9.9, name="K")
    monkeypatch.setattr("lotoia.clients.whatsapp_service.answer_owner", lambda *_, **__: "ok")
    states = WhatsAppStateRepository(db_path)
    states.set_awaiting_concurso(OWNER)
    assert _send(db_path, OWNER, "quais as mais atrasadas?")["message"] == "ok"
    assert not states.is_awaiting_concurso(OWNER)


def test_signup_in_progress_does_not_go_to_google(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("lotoia.clients.whatsapp_service.answer_owner", lambda *_, **__: pytest.fail("vazou"))
    WhatsAppStateRepository(db_path).set_state(OWNER, STATE_NAME)
    _send(db_path, OWNER, "Maria da Silva")


# --- Respostas -------------------------------------------------------------------


def test_least_drawn_numbers_in_the_window(db_path: Path) -> None:
    message = _ask(db_path, consulta="frequencia", ordem="menos", concursos=3, quantidade=2)
    assert "2 dezenas que menos saíram" in message
    assert "Últimos 3 concursos (3002 a 3004)" in message
    assert "*16*: 1 vez (33,3%)" in message and "*17*" in message and "*18*" not in message


def test_window_larger_than_the_history_says_what_was_read(db_path: Path) -> None:
    message = _ask(db_path, consulta="frequencia", ordem="mais", concursos=300)
    assert "Todos os 4 concursos" in message
    assert message.splitlines()[3] == "*11*: 4 vezes (100,0%)"


def test_game_uses_the_most_drawn_numbers(db_path: Path) -> None:
    message = _ask(db_path, consulta="gerar_jogos", base="mais_saem", tamanho=15)
    assert "Jogo 01:\n01 02 03 04 05 06 07 08 09 10 11 12 13 14 15" in message
    assert "só com 15" not in message


def test_game_honours_fixed_and_excluded_numbers_and_limits(db_path: Path) -> None:
    message = _ask(
        db_path, consulta="gerar_jogos", base="mais_saem", dezenas=[25], excluir=[1], quantidade=50, tamanho=16
    )
    games = [line for line in message.splitlines() if len(line.split()) == 15 and line[:2].isdigit()]
    assert len(games) == len(set(games)) == 10
    assert all("25" in game.split() and "01" not in game.split() for game in games)
    assert "até 10 jogos" in message and "só com 15 dezenas" in message


def test_games_are_saved_and_checked_by_themselves(db_path: Path) -> None:
    message = _ask(db_path, consulta="gerar_jogos", base="mais_saem", quantidade=2)
    (lot,) = load_lot_cards(db_path)
    contest = lot.target_contest
    assert contest and f"lote {lot.lot_id} do painel, para a conferência do concurso {contest}" in message
    assert len(lot.cards) == 2 and lot.cards[0] == tuple(LOW)
    assert check_ready_lots(db_path) == []

    with get_session(db_path) as session:
        session.add(
            LotofacilOfficialHistory(
                contest_number=contest, numbers=",".join(f"{n:02d}" for n in LOW), numbers_signature="novo"
            )
        )
        session.commit()
    assert check_ready_lots(db_path) == [lot.lot_id]
    assert load_latest_checks(db_path)[lot.lot_id].hits[0] == 15


def test_games_arrive_even_when_they_cannot_be_saved(db_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(owner_queries, "resolve_open_contest", lambda _: None)
    message = _ask(db_path, consulta="gerar_jogos", base="mais_saem")
    assert "Jogo 01:" in message and "Não consegui salvar" in message


@pytest.mark.parametrize("lost", [{}, {"base": "padrao_lotoia"}, {"base": "nao_informada"}])
def test_written_base_wins_over_a_bad_reading(db_path: Path, lost: dict[str, Any]) -> None:
    """Frase real de Kleyson em 2026-12-31, que saiu pelo padrão da LotoIA."""
    text = 'faça um jogo de 15 dezenas baseado nos números que mais saem"'
    reader = lambda *_, **__: {"consulta": "gerar_jogos", **lost}  # noqa: E731
    message = owner_queries.answer_owner(text, db_path=db_path, reader=reader)
    assert "com as dezenas que mais saíram" in message
    assert "01 02 03 04 05 06 07 08 09 10 11 12 13 14 15" in message


@pytest.mark.parametrize(
    ("text", "query", "expected"),
    [
        ("me traga nos últimos 300 concursos as Dezenas que menos saiu", "frequencia", {"ordem": "menos", "concursos": 300}),
        ("as mais sorteadas nos 50 últimos", "frequencia", {"ordem": "mais", "concursos": 50}),
        ("2 jogos com as frias", "gerar_jogos", {"base": "menos_saem"}),
        ("jogo com as mais atrasadas", "gerar_jogos", {"base": "mais_atrasadas"}),
        ("jogo com as que mais saíram e as atrasadas", "gerar_jogos", {}),
        ("um jogo sem as que mais saem", "gerar_jogos", {}),
        ("um jogo pra mim", "gerar_jogos", {}),
        ("quantos pares mais saem?", "padrao", {}),
    ],
)
def test_written_words(text: str, query: str, expected: dict[str, Any]) -> None:
    assert owner_queries.with_written_words({"consulta": query}, text) == {"consulta": query, **expected}


PASTED = """ Concurso 3004
30/12/2026

11 12 13 14 15 16 17 18 19 20 21 22 23 24 25

15 acertos: R$ 777.989,96
14 acertos: R$ 1.664,56
11 acertos: R$ 7,00
Quantas vezes esse jogo já foi sorteado?"""


def _answer(db_path: Path, text: str, **read: Any) -> str:
    return owner_queries.answer_owner(text, db_path=db_path, reader=lambda *_, **__: dict(read))


@pytest.mark.parametrize(
    "text",
    [
        "Quantas vezes esse jogos já saiu ?",
        PASTED,
        "No concurso 3004 as dezenas que foram sorteadas já saíram antes as mesmas dezenas?",
    ],
)
@pytest.mark.parametrize("query", ["ajuda", "analisar_cartao", "resultado", "ja_saiu"])
def test_was_this_game_drawn_before(db_path: Path, text: str, query: str) -> None:
    """As três perguntas de Kleyson em 30/12/2026, mesmo com o Gemini lendo errado."""
    assert "Concurso 3004" in _answer(db_path, "Qual foi o último resultado?", consulta="resultado")
    message = _answer(db_path, text, consulta=query)
    assert "11 12 13 14 15 16 17 18 19 20 21 22 23 24 25" in message
    counted = "quantas vezes" in text.lower()
    assert ("1 vez, só" if counted else "Não. Só saiu") + " no próprio concurso 3004." in message
    assert "5 dezenas iguais, 3 vezes, a última no concurso 3003" in message


def test_repeated_game_lists_the_other_contests(db_path: Path) -> None:
    message = _answer(db_path, "as dezenas do concurso 3003 já saíram antes?", consulta="ja_saiu")
    assert "Sim, saiu 2 vezes: concursos 3001 e 3002." in message
    assert "Além do próprio concurso 3003." in message
    typed = _answer(db_path, "1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 já saiu?", consulta="ajuda")
    assert "Sim, saiu 3 vezes: concursos 3001, 3002 e 3003." in typed


def test_this_game_means_the_games_just_sent(db_path: Path) -> None:
    _answer(db_path, "2 jogos com os que mais saem", consulta="gerar_jogos", quantidade=2)
    message = _answer(db_path, "esses jogos já saíram?", consulta="ajuda")
    assert "Jogo 01:" in message and "Jogo 02:" in message
    assert "Sim, saiu 3 vezes" in message and "Não, nunca saiu." in message
    last = _answer(db_path, "as dezenas do último resultado já saíram antes?", consulta="ja_saiu")
    assert "próprio concurso 3004" in last


def test_old_answers_are_not_this_game(db_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    old = datetime.now(UTC) - 2 * owner_queries.FOLLOW_UP_TTL
    monkeypatch.setattr(owner_queries, "_last_cards", (old, (tuple(LOW),), 0))
    assert "próprio concurso 3004" in _answer(db_path, "esse jogo já saiu?", consulta="ja_saiu")


def test_unknown_contest_and_few_numbers(db_path: Path) -> None:
    assert "não está no banco" in _answer(db_path, "as dezenas do concurso 9999 já saíram?", consulta="ja_saiu")
    few = _answer(db_path, "quantas vezes essas dezenas já saíram: 13 e 14", consulta="dezenas", dezenas=[13, 14])
    assert "Dezenas pedidas" in few


@pytest.mark.parametrize(
    "text", ["", "13 14 15", "30/12/2026 às 21:00", "01 01 02 03 04 05 06 07 08 09 10 11 12 13 14", "1 a 99 2026"]
)
def test_text_without_a_whole_game(text: str) -> None:
    assert owner_queries.written_card(text) == []


def test_written_card_formats() -> None:
    for separator in (" ", ", ", "-", " - ", "; "):
        assert owner_queries.written_card(f"analise {separator.join(f'{n:02d}' for n in LOW)}.") == list(LOW)


def _free(db_path: Path, *plans: dict[str, Any], text: str = "qual dupla mais saiu em março?") -> tuple[str, list[dict[str, Any]]]:
    calls: list[dict[str, Any]] = []

    def writer(_: str, **context: Any) -> dict[str, Any]:
        calls.append(context)
        return plans[len(calls) - 1]

    reader = lambda *_, **__: {"consulta": "livre"}  # noqa: E731
    return owner_queries.answer_owner(text, db_path=db_path, reader=reader, writer=writer), calls


def test_free_query_shows_the_answer_and_how_it_was_done(db_path: Path) -> None:
    sql = """SELECT a.dezena AS dezena_1, b.dezena AS dezena_2, count(*) AS vezes, 100.0 AS percentual
        FROM sorteadas a JOIN sorteadas b ON a.concurso = b.concurso AND a.dezena < b.dezena
        GROUP BY 1, 2 ORDER BY 3 DESC, 1, 2 LIMIT 1"""
    message, _ = _free(db_path, {"sql": sql, "titulo": "Dupla que mais saiu", "calculo": "Contei os pares."})
    assert "🧮 *Dupla que mais saiu*" in message
    assert "dezena 1: *11*, dezena 2: *12*, vezes: *4*, percentual: *100,0%*" in message
    assert "Como calculei: Contei os pares." in message and "até o 3004" in message
    assert "pode ter erro" in message and "prêmio gravado" not in message


def test_free_query_about_prizes_tells_how_many_contests_have_them(db_path: Path) -> None:
    with get_session(db_path) as session:
        row = session.get(LotofacilOfficialHistory, 3004)
        row.metadata_json = json.dumps(
            {"listaRateioPremio": [{"faixa": 1, "valorPremio": 777989.96, "numeroDeGanhadores": 2}]}
        )
        session.commit()
    sql = "SELECT c.data, p.valor, p.ganhadores FROM premios p JOIN concursos c USING (concurso) WHERE p.acertos = 15"
    message, _ = _free(db_path, {"sql": sql, "titulo": "Maior prêmio", "calculo": "x"})
    assert "data: *04/12/2026*, valor: *R$ 777.989,96*, ganhadores: *2*" in message
    assert "Só 1 dos 4 concursos têm prêmio gravado" in message


def test_free_query_counts_the_contests_nobody_won(db_path: Path) -> None:
    winners = {3001: 0, 3002: 1, 3003: 0, 3004: 0}
    with get_session(db_path) as session:
        for contest, count in winners.items():
            tier = {"faixa": 1, "valorPremio": 1000.0 * count, "numeroDeGanhadores": count}
            session.get(LotofacilOfficialHistory, contest).metadata_json = json.dumps({"listaRateioPremio": [tier]})
        session.commit()
    wrong = [
        "SELECT count(*) AS vezes FROM concursos WHERE concurso NOT IN (SELECT concurso FROM premios WHERE acertos = 15)",
        "SELECT count(*) AS vezes FROM concursos c WHERE NOT EXISTS (SELECT 1 FROM premios p WHERE p.concurso = c.concurso)",
        "SELECT count(*) AS vezes FROM concursos c LEFT JOIN premios p USING (concurso) WHERE p.concurso IS NULL",
    ]
    right = "SELECT sum(acumulou) AS vezes, count(acumulou) AS total_concursos FROM concursos"
    for sql in wrong:
        plans = [{"sql": text, "titulo": "Sem ganhador", "calculo": "x"} for text in (sql, right)]
        message, calls = _free(db_path, *plans, text="quantas vezes ninguém fez 15 pontos?")
        assert "vezes: *3*, total concursos: *4*" in message
        assert "ganhadores = 0" in calls[1]["failed"][1]
    streak = """WITH fora AS (SELECT concurso, concurso - row_number() OVER (ORDER BY concurso) AS trecho
        FROM concursos WHERE acumulou = 1)
        SELECT count(*) AS concursos_seguidos, min(concurso) AS do_concurso, max(concurso) AS ao_concurso
        FROM fora GROUP BY trecho ORDER BY 1 DESC LIMIT 1"""
    message, _ = _free(db_path, {"sql": streak, "titulo": "Sequência", "calculo": "x"})
    assert "concursos seguidos: *2*, do concurso: *3003*, ao concurso: *3004*" in message


def test_free_query_cannot_see_clients_or_change_draws(db_path: Path) -> None:
    ClientRepository(db_path).activate_client(phone=STRANGER, plan="completo", valor_pago=9.9, name="Ana")
    attacks = [{"sql": "SELECT phone FROM lotoia_clients"}, {"sql": "DELETE FROM concursos"}]
    message, calls = _free(db_path, *attacks)
    assert "Não consegui montar" in message and "Ana" not in message and STRANGER not in message
    assert calls[1]["failed"][0] == "SELECT phone FROM lotoia_clients"
    assert "Concurso 3004" in _ask(db_path, consulta="resultado")


def test_free_query_is_corrected_once(db_path: Path) -> None:
    good = {"sql": "SELECT count(*) AS concursos FROM concursos", "titulo": "Total", "calculo": "Contei."}
    message, calls = _free(db_path, {"sql": "SELECT nada FROM concursos"}, good)
    assert "concursos: *4*" in message and len(calls) == 2


def test_free_query_without_sql_or_rows(db_path: Path) -> None:
    refused, _ = _free(db_path, {"sql": "", "calculo": "Não dá para prever o próximo sorteio."})
    assert "Não consigo responder" in refused and "prever" in refused
    empty, _ = _free(db_path, {"sql": "SELECT concurso FROM concursos WHERE soma = 1"})
    assert "Nenhum concurso atende" in empty


def test_free_query_knows_the_last_game_and_leaves_few_numbers_alone(db_path: Path) -> None:
    _answer(db_path, "último resultado", consulta="resultado")
    plan = {"sql": "SELECT 1 AS vezes"}
    _, calls = _free(db_path, plan, text="quantos múltiplos de 4 tem esse jogo?")
    assert calls[0]["shown"].startswith("11 12 13")
    _, calls = _free(db_path, plan, text="essas dezenas 13 e 14 já saíram juntas?")
    assert len(calls) == 1


def test_plain_game_request_uses_the_lotoia_generator(db_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(owner_queries, "generate_ranked_games", lambda **_: [{"numbers": list(HIGH)}, {"numbers": list(LOW)}])
    unsaid = _ask(db_path, consulta="gerar_jogos", base="nao_informada")
    assert "11 12 13" in unsaid and "Não identifiquei uma base" in unsaid
    assert "Não identifiquei" not in _ask(db_path, consulta="gerar_jogos", base="padrao_lotoia")


def test_other_queries(db_path: Path) -> None:
    assert "*01*: 1 concurso sem sair" in _ask(db_path, consulta="atraso", quantidade=3)
    assert "*13*: 4 vezes (100,0%), saiu no último" in _ask(db_path, consulta="dezenas", dezenas=[13])
    assert "Concurso 3004" in _ask(db_path, consulta="resultado")
    assert "não está no banco" in _ask(db_path, consulta="resultado", concurso=9999)
    assert "fechou no concurso 3004" in _ask(db_path, consulta="ciclo")
    assert "Os valores mais comuns" in _ask(db_path, consulta="padrao", padrao="fibonacci")
    assert "Concurso 3005" in _ask(db_path, consulta="proximo_concurso")


def test_card_is_read_against_every_contest(db_path: Path) -> None:
    with get_session(db_path) as session:
        for contest in range(2801, 3001):
            numbers = sorted((contest * 7 + step * 3) % 25 + 1 for step in range(15))
            session.add(
                LotofacilOfficialHistory(
                    contest_number=contest,
                    numbers=",".join(f"{n:02d}" for n in numbers),
                    numbers_signature=str(contest),
                )
            )
        session.commit()
    message = _ask(db_path, consulta="analisar_cartao", dezenas=list(LOW))
    assert "Se tivesse jogado nos 204 concursos" in message and "15 acertos: 3 vezes" in message


@pytest.mark.parametrize(
    "request_", [{}, {"consulta": "apagar_banco"}, {"consulta": "ajuda"}, {"consulta": "padrao", "padrao": "x"}]
)
def test_unknown_request_gets_help(db_path: Path, request_: dict[str, Any]) -> None:
    assert _ask(db_path, **request_) == owner_queries.HELP_MESSAGE


def test_invalid_numbers_are_explained(db_path: Path) -> None:
    reader = lambda *_, **__: {"consulta": "dezenas", "dezenas": [30]}  # noqa: E731
    assert "01 a 25" in owner_queries.answer_owner("e a 30?", db_path=db_path, reader=reader)


def test_follow_up_carries_the_previous_question(db_path: Path) -> None:
    seen = []

    def reader(text: str, *, previous: str) -> dict[str, Any]:
        seen.append(previous)
        return {"consulta": "ajuda"}

    for text in ("primeira", "e a segunda"):
        owner_queries.answer_owner(text, db_path=db_path, reader=reader)
    assert seen == ["", "primeira"]


def test_unexpected_failure_does_not_break_the_bot(db_path: Path) -> None:
    def reader(*_: Any, **__: Any) -> dict[str, Any]:
        raise RuntimeError("banco fora")

    assert owner_queries.answer_owner("oi?", db_path=db_path, reader=reader) == owner_queries.FAILED_MESSAGE


def test_cards_are_distinct_and_refuse_impossible_requests() -> None:
    scores = {n: 26 - n for n in range(1, 26)}
    cards = frequency_cards(scores, 10)
    assert cards[0] == tuple(range(1, 16)) and len(set(cards)) == 10
    with pytest.raises(ValueError):
        frequency_cards(scores, 1, fixed=[1], excluded=[1])
    with pytest.raises(ValueError):
        frequency_cards(scores, 1, excluded=range(1, 12))


# --- Gemini ----------------------------------------------------------------------


def test_without_key_the_owner_is_told_and_google_is_not_called(db_path: Path) -> None:
    google = _Google()
    with pytest.raises(GeminiError, match="GEMINI_API_KEY"):
        read_question("oi?", session=google)
    assert google.calls == []
    assert "GEMINI_API_KEY" in _send(db_path, OWNER, "quais as mais atrasadas?")["message"]


def test_only_the_masked_text_goes_out(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "segredo")
    google = _Google((200, {"consulta": "ciclo"}))
    text = "ciclo do cliente 123.456.789-09, cel (66) 99235-8330"
    assert read_question(text, session=google) == {"consulta": "ciclo"}
    url, sent = google.calls[0]
    body = json.dumps(sent["json"], ensure_ascii=False)
    assert "123.456" not in body and "8330" not in body
    assert "segredo" not in body and "segredo" not in url


def test_sql_request_sends_the_tables_and_no_results(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    google = _Google((200, {"sql": "SELECT 1"}))
    found = gemini_reader.write_sql(
        "e do cel (66) 99235-8330?", previous="oi", shown="01 02", failed=("SELECT x", "no such column: x"), session=google
    )
    assert found == {"sql": "SELECT 1"}
    body = json.dumps(google.calls[0][1]["json"], ensure_ascii=False)
    assert "CREATE TABLE sorteadas" in body and "no such column: x" in body and "8330" not in body


def test_mask_keeps_cards_and_contests() -> None:
    text = "analise 01 02 03 04 05 06 07 08 09 10 11 12 13 14 15 no 3867"
    assert safe_text(text) == text
    assert safe_text("01-02-03-04-05-06-07-08-09-10-11-12-13-14-15").count("#") == 0


@pytest.mark.parametrize(
    ("answers", "expected"),
    [
        ([(429, {})], gemini_reader.LIMIT_MESSAGE),
        ([(403, {})], gemini_reader.KEY_REFUSED_MESSAGE),
        ([(503, {}), (503, {})], gemini_reader.UNAVAILABLE_MESSAGE),
    ],
)
def test_google_failures_have_clear_messages(
    answers: list[tuple[int, Any]], expected: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    with pytest.raises(GeminiError) as error:
        read_question("oi?", session=_Google(*answers))
    assert str(error.value) == expected


def test_busy_google_is_tried_once_more(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    google = _Google((503, {}), (200, {"consulta": "atraso"}))
    assert read_question("atrasadas?", session=google) == {"consulta": "atraso"}


# --- Perguntas sobre um jogo, testadas por Kleyson em 30/12/2026 -------------------


def _no_gemini(db_path: Path, text: str) -> str:
    return owner_queries.answer_owner(text, db_path=db_path, reader=lambda *_, **__: pytest.fail("foi ao Gemini"))


def test_each_question_about_a_game_gets_its_own_answer(db_path: Path) -> None:
    """O jogo da conversa é o do 3004 (11 a 25); os outros concursos têm de 01 a 15, 5 iguais."""
    for text, expected in [
        ("o jogo do concurso 3004 já saiu antes?", "Não. Só saiu no próprio concurso 3004."),
        ("Em quantos concursos até o 3004 esse jogo apareceu?", "1 vez, só no próprio concurso 3004."),
        ("Quantas vezes esse jogo saiu no concurso 3002?", "Nenhuma. Esse jogo não saiu no concurso 3002."),
        ("Qual foi a menor aproximação (mínimo de acertos) desse jogo?", "Mínimo: 5 acertos, 3 vezes"),
        ("maior aproximação desse jogo?", "Máximo: 5 acertos, 3 vezes, concursos 3001, 3002 e 3003."),
        ("Quantas vezes esse jogo já bateu 5 dezenas?", "5 acertos: 3 vezes"),
        ("Em qual concurso foi a última ocorrência de 5 acertos desse jogo?", "foi no concurso 3003. Ao todo, 3 vezes."),
        ("Esse jogo já fez 14 ou 15 pontos em algum concurso anterior ao 3004?", "Não, nunca fez."),
        ("esse jogo é inédito?", "É inédito. Só saiu no próprio concurso 3004."),
        ("Tirando o próprio concurso 3004, ele já saiu em algum outro?", "Não. Só saiu no próprio concurso 3004."),
        ("esse jogo tem garantia de sair no 3005?", "Não. Nenhum jogo tem garantia de sair."),
    ]:
        message = _no_gemini(db_path, text)
        assert expected in message, text
        assert "Jogo do concurso 3004:\n11 12 13" in message, text
    assert "Todos os 4 concursos, até o 3004" in _no_gemini(db_path, "Qual foi o intervalo de base consultado nessa verificação?")
    assert "concurso 3005 não está no banco" in _no_gemini(db_path, "Esse jogo já saiu no concurso 3005?")
    assert "Jogo do concurso 3001:" in _no_gemini(db_path, "Esse mesmo diagnóstico vale para o jogo do concurso 3001?")


def test_pasted_old_result_is_not_its_own_repetition(db_path: Path) -> None:
    pasted = PASTED.replace("3004", "3002").replace(" ".join(map(str, HIGH)), " ".join(f"{n:02d}" for n in LOW))
    message = _no_gemini(db_path, pasted)
    assert "3 vezes: concursos 3001, 3002 e 3003." in message and "Jogo do concurso 3002:" in message


def test_prizes_of_a_game_tell_what_is_missing(db_path: Path) -> None:
    question = f"quanto esse jogo ganhou com 15 acertos? {' '.join(f'{n:02d}' for n in LOW)}"
    assert "Não tenho o valor" in _no_gemini(db_path, question)
    with get_session(db_path) as session:
        session.get(LotofacilOfficialHistory, 3002).metadata_json = json.dumps(
            {"listaRateioPremio": [{"faixa": 1, "valorPremio": 1000.5, "numeroDeGanhadores": 2}]}
        )
        session.commit()
    message = _no_gemini(db_path, question)
    assert "• Concurso 3002, 15 acertos: R$ 1.000,50" in message and "Faltam 2 vezes sem valor" in message
    assert "a partir de 11" in _no_gemini(db_path, "e qual o prêmio das vezes que o jogo do concurso 3004 fez 5 pontos?")


@pytest.mark.parametrize(
    "text",
    [
        "quantas vezes esse jogo saiu nas segundas de 2026?",
        "esse jogo tem quantos pares?",
        "quantas dezenas esse jogo repetiu do concurso anterior?",
        "quantas vezes essas dezenas saíram?",
        "quantas vezes essas dezenas já saíram: 13 e 14",
        "resultado do concurso 3001",
        "qual foi o prêmio do concurso 3001?",
        "faça um jogo com as que mais saem",
        "analise o cartão 01 02 03 04 05 06 07 08 09 10 11 12 13 14 15",
        "Qual foi o maior intervalo sem sair a dezena 13?",
    ],
)
def test_other_questions_still_go_to_gemini(text: str) -> None:
    assert game_questions.read_game_question(text, following=True) is None


# --- O que passa de uma pergunta para a outra --------------------------------------


def test_only_a_continuation_carries_the_previous_question(db_path: Path) -> None:
    seen: list[str] = []

    def reader(_: str, *, previous: str = "") -> dict[str, Any]:
        seen.append(previous)
        return {"consulta": "ajuda"}

    first = "Qual dupla mais saiu em março de 2025?"
    for text in (first, "Qual foi o maior intervalo sem sair a dezena 13?", "e a dezena 14?", "e a 15?", "em 2024"):
        owner_queries.answer_owner(text, db_path=db_path, reader=reader)
    assert seen[:3] == ["", "", "Qual foi o maior intervalo sem sair a dezena 13?"]
    assert "intervalo" in seen[3] and "intervalo" in seen[4] and "2025" not in " ".join(seen)


def test_free_answer_names_pairs_and_runs(db_path: Path) -> None:
    plan = {"sql": "SELECT '07 10' AS dezena, 4 AS vezes", "titulo": "Duplas mais sortidas", "calculo": "x"}
    message, _ = _free(db_path, plan)
    assert "🧮 *Duplas mais sorteadas*" in message and "dupla: *07 10*" in message
    run, _ = _free(db_path, {"sql": gemini_reader.GAP_EXAMPLE, "titulo": "Intervalo", "calculo": "x"})
    assert "Nenhum concurso" in run  # A 13 saiu nos quatro concursos do teste.
    fixed = gemini_reader.GAP_EXAMPLE.replace("= 13)", "= 1)")
    run, _ = _free(db_path, {"sql": fixed, "titulo": "Intervalo", "calculo": "x"})
    assert "concursos seguidos: *1*, do concurso: *3004*, ao concurso: *3004*" in run


# --- Nunca o mesmo jogo no mesmo concurso (Kleyson, 31/12/2026) ---------------------


@pytest.mark.parametrize("base", ["mais_saem", "menos_saem", "mais_atrasadas"])
def test_owner_never_gets_the_same_game_twice(db_path: Path, base: str) -> None:
    first = _ask(db_path, consulta="gerar_jogos", base=base, quantidade=3)
    second = _ask(db_path, consulta="gerar_jogos", base=base, quantidade=5)
    cards = [card for lot in load_lot_cards(db_path) for card in lot.cards]
    assert len(cards) == len(set(cards)) == 8
    assert "Troquei" not in first and "Troquei 3 jogos que já estavam salvos" in second


def test_owner_pattern_games_are_not_repeated(db_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pool = [{"numbers": list(range(start, start + 15))} for start in range(1, 5)]
    monkeypatch.setattr(owner_queries, "generate_ranked_games", lambda total_games, **_: pool[: total_games + 1])
    for _ in range(2):
        assert "Salvos no lote" in _ask(db_path, consulta="gerar_jogos", base="padrao_lotoia")
    cards = [card for lot in load_lot_cards(db_path) for card in lot.cards]
    assert len(cards) == len(set(cards)) == 2


def test_order_without_new_games_says_so(db_path: Path) -> None:
    order = {"consulta": "gerar_jogos", "base": "mais_saem", "dezenas": list(range(1, 15))}
    assert "Só havia" not in _ask(db_path, **order, quantidade=8)
    assert "Só havia 3 jogos novos" in _ask(db_path, **order, quantidade=8)
    assert "já estão salvos para o concurso" in _ask(db_path, **order)
    assert len(load_lot_cards(db_path)) == 2


def test_clients_get_new_games_but_may_match_each_other(db_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def generator(*, total_games: int, seed: int, **_: Any) -> list[dict[str, Any]]:
        first = [{"numbers": list(LOW)}]
        return (first + [{"numbers": sorted(Random(seed + n).sample(range(1, 26), 15))} for n in range(total_games)])[:total_games]

    monkeypatch.setattr("lotoia.clients.whatsapp_service.generate_ranked_games", generator)
    sent = {}
    for phone in (STRANGER, "5511977776666"):
        ClientRepository(db_path).activate_client(phone=phone, plan="completo", valor_pago=9.9, name="A")
        sent[phone] = [tuple(g["numbers"]) for _ in range(2) for g in _send(db_path, phone, "2 jogos")["games"]]
        assert len(sent[phone]) == len(set(sent[phone])) == 4
    assert all(tuple(LOW) in cards for cards in sent.values())


def test_generator_that_only_repeats_is_refused() -> None:
    with pytest.raises(RuntimeError):
        new_games(lambda count: [{"numbers": list(LOW)}] * count, 2, set())


# --- Grupos de dezenas que mais saíram juntos (pergunta de Kleyson em 31/12/2026) ----


def test_groups_match_a_plain_count() -> None:
    draws = [Draw(contest=n, date="", numbers=sorted(Random(n).sample(range(1, 26), 15))) for n in range(1, 61)]
    for size in (2, 3, 7, 13, 15):
        counted: Counter[tuple[int, ...]] = Counter()
        for draw in draws:
            counted.update(combinations(draw.numbers, size))
        found = rank_groups(draws, size, 10)
        best = max(counted.values())
        assert (found.best, found.tied) == (best, sum(value == best for value in counted.values()))
        assert [len(g.contests) for g in found.groups] == [value for _, value in counted.most_common(10)]
        assert all(counted[g.numbers] == len(g.contests) for g in found.groups)


def test_repeated_groups_answer_without_gemini(db_path: Path) -> None:
    message = _no_gemini(db_path, "Quais as 14 dezenas iguais que mais se repetiram ?")
    assert "Grupos de 14 dezenas" in message and "O máximo foi 3 vezes, com 15 empatados." in message
    assert "Mostro 10." in message and "3 vezes: concursos 3001, 3002 e 3003" in message
    whole = _no_gemini(db_path, "mesmas 15 dezenas que mais se repetiram")
    assert "01 02 03 04 05 06 07 08 09 10 11 12 13 14 15" in whole and "empatad" not in whole
    assert "saiu mais de uma vez" in _no_gemini(db_path, "grupos de 13 dezenas que mais saíram no último ano 2026 do 3003 ao 3004")
    assert "Não há concursos" in _no_gemini(db_path, "qual dupla mais saiu em 2010?")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Quais as 13 dezenas iguais que mais se repetiram ?", {"size": 13}),
        ("quais 13 números mais saíram juntos?", {"size": 13}),
        ("as 5 duplas que mais saíram nos últimos 200 concursos", {"size": 2, "quantity": 5, "last": 200}),
        ("combinações de quatorze dezenas mais repetidas", {"size": 14}),
        ("Qual dupla mais saiu nas segundas de 2026?", {"size": 2, "weekday": "segunda", "year": 2026}),
        ("trio que mais saiu do 3000 ao 3500", {"size": 3, "first_contest": 3000, "last_contest": 3500}),
    ],
)
def test_group_questions(text: str, expected: dict[str, Any]) -> None:
    assert group_questions.read_group_question(text) == group_questions.GroupQuestion(**expected)


@pytest.mark.parametrize(
    "text",
    [
        "quais as 13 dezenas que mais saíram?",
        "qual dupla mais saiu com a 13?",
        "qual dupla menos saiu?",
        "qual trio de pares mais saiu?",
        "faça um jogo com a dupla que mais saiu",
        "números que mais saem na quina",
        "quantas vezes esse jogo fez 13 dezenas iguais?",
        "qual dupla mais saiu em março?",
    ],
)
def test_not_a_group_question(text: str) -> None:
    assert group_questions.read_group_question(text) is None


def test_group_follow_up_keeps_the_period(db_path: Path) -> None:
    _no_gemini(db_path, "grupos de 13 dezenas que mais saíram nos últimos 2 concursos")
    message = _answer(db_path, "e de 14?", consulta="grupos", tamanho=14)
    assert "Grupos de 14 dezenas" in message and "2 concursos, do 3003 ao 3004" in message


def test_group_with_a_condition_goes_to_the_free_query(db_path: Path) -> None:
    calls = []

    def writer(*_: Any, **__: Any) -> dict[str, Any]:
        calls.append(1)
        return {"sql": "SELECT 1 AS vezes", "titulo": "x", "calculo": "x"}

    reader = lambda *_, **__: {"consulta": "grupos", "tamanho": 2}  # noqa: E731
    owner_queries.answer_owner("qual dupla mais saiu com a 13?", db_path=db_path, reader=reader, writer=writer)
    assert calls


def test_refusal_has_no_technical_words(db_path: Path) -> None:
    technical = "Nao e possivel gerar combinacoes com consultas SQL simples devido aos limites de desempenho."
    message, _ = _free(db_path, {"sql": "", "calculo": technical})
    assert "SQL" not in message and "Tente perguntar de outro jeito" in message
    message, _ = _free(db_path, {"sql": "", "calculo": "O horário do sorteio não está guardado."})
    assert "O horário do sorteio não está guardado." in message


# --- Falhas da medição com 50 perguntas (2026-12-31) ------------------------------


def _without_google(db_path: Path, text: str) -> str:
    return owner_queries.answer_owner(text, db_path=db_path, reader=lambda *_, **__: pytest.fail("foi ao Gemini"))


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # O concurso 3001 tem 1 a 15 e o 3004 tem 11 a 25: cinco dezenas iguais.
        ("Quantos acertos o jogo do concurso 3001 fez no concurso 3004?", "5 acertos no concurso 3004.*\nDezenas iguais: 11 12 13 14 15"),
        ("Quantos concursos tiveram 7 dezenas pares?", "*4 vezes* (100,0%)"),
        ("Quantas vezes saíram 8 ímpares?", "*4 vezes* (100,0%)"),
        ("Quantos concursos tiveram 11 pares?", "Nenhuma vez."),
        ("Quantos concursos tiveram 6 primos nos últimos 2?", "*1 vez* (50,0%)\nNo concurso 3003."),
        ("Qual jogo já se repetiu?", "01 02 03 04 05 06 07 08 09 10 11 12 13 14 15*\n3 vezes: concursos 3001, 3002 e 3003"),
        ("Qual jogo de 15 dezenas ainda não saiu ?", "Faltam *3.268.758* dos 3.268.760 jogos possíveis. Já saíram 2."),
    ],
)
def test_measured_failures_are_answered_without_google(db_path: Path, text: str, expected: str) -> None:
    assert expected in _without_google(db_path, text)


@pytest.mark.parametrize(
    "text", ["Quantos concursos tiveram mais de 10 pares?", "Quantos concursos em 2026 tiveram 10 pares?", "já saiu 12 pares?"]
)
def test_pattern_value_with_other_conditions_goes_to_the_free_query(db_path: Path, text: str) -> None:
    plan = {"sql": "SELECT count(*) AS vezes FROM concursos", "titulo": "Pares", "calculo": "contei"}
    answer = owner_queries.answer_owner(
        text, db_path=db_path, reader=lambda *_, **__: {"consulta": "padrao", "padrao": "pares"}, writer=lambda *_, **__: plan
    )
    assert "vezes: *4*" in answer


def test_common_values_table_is_kept(db_path: Path) -> None:
    answer = owner_queries.answer_owner(
        "Quantos pares costumam sair?", db_path=db_path, reader=lambda *_, **__: {"consulta": "padrao", "padrao": "pares"}
    )
    assert "Os valores mais comuns" in answer
