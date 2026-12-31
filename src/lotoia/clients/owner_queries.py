"""Consultas do dono pelo WhatsApp, em texto livre.

O Gemini transforma a frase em campos e, fora das consultas prontas, monta um SQL que só enxerga uma
cópia dos sorteios (draws_sandbox.py). Os números saem sempre dos concursos do banco.
Os comandos do bot (TESTE, ASSINAR, RESULTADO, quantidades) seguem o caminho de todos.
"""

from __future__ import annotations

import logging
import random
import re
from collections.abc import Callable, Sequence
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from lotoia.clients.constants import OWNER_WHATSAPP
from lotoia.clients.draw_schedule import (
    SAO_PAULO,
    bets_close,
    next_contest,
    next_open_draw,
    resolve_open_contest,
)
from lotoia.clients.free_trial import is_trial_request
from lotoia.clients.game_questions import (
    GameQuestion,
    answer_game_question,
    has_condition,
    read_game_question,
    written_card,
)
from lotoia.clients.game_questions import join_numbers as _join
from lotoia.clients.game_questions import times as _times
from lotoia.clients.gemini_reader import BASES, QUERIES, GeminiError, read_question, write_sql
from lotoia.clients.group_questions import (
    GroupQuestion,
    answer_group_question,
    answer_never_drawn,
    asks_never_drawn,
    has_period,
    read_group_question,
)
from lotoia.clients.interactive_menu import is_greeting
from lotoia.clients.pattern_questions import answer_pattern_question, names_a_value, read_pattern_question
from lotoia.clients.phone_utils import phone_lookup_candidates
from lotoia.clients.subscription import is_subscribe_request
from lotoia.data.loader import load_draws_from_database
from lotoia.generator.engine import generate_ranked_games
from lotoia.governance.lei15_core_002_sovereign import BATCH_LABEL
from lotoia.operations.contest_games import card_of, new_games, saved_cards
from lotoia.operations.contest_prizes import load_contest_prizes, load_prize_rows
from lotoia.public.persistence import GenerationEventRepository
from lotoia.statistics.contest_queries import QUERY_LABELS, ContestHistory, parse_card
from lotoia.statistics.draws_sandbox import SandboxError, SandboxResult, build_sandbox, run_query
from lotoia.statistics.frequency_cards import frequency_cards
from lotoia.statistics.official_pattern_memory import DRAW_SIZE, TOTAL_NUMBERS, learn_official_patterns
from lotoia.statistics.prize_value import format_brl

logger = logging.getLogger(__name__)

DEFAULT_LIST = 10
MAX_GAMES = 10
PATTERN_ROWS = 6
FREE_ROWS = 15
FOLLOW_UP_TTL = timedelta(minutes=10)

HELP_MESSAGE = (
    "Pode me perguntar sobre a Lotofácil do seu jeito. Exemplos:\n\n"
    "• As dezenas que menos saíram nos últimos 300 concursos\n"
    "• Faça um jogo com as que mais saem\n"
    "• Quais dezenas estão mais atrasadas?\n"
    "• Quantas vezes saiu a 13 nos últimos 100?\n"
    "• Resultado do último concurso\n"
    "• Quantos pares costumam sair?\n"
    "• O que falta para fechar o ciclo?\n"
    "• Esse jogo já saiu antes?\n"
    "• Analise o cartão 01 02 03... (15 dezenas)\n"
    "• Quando é o próximo sorteio?\n"
    "• Qual dupla mais saiu nas segundas de 2026?\n"
    "• Quais as 13 dezenas iguais que mais se repetiram?"
)
FAILED_MESSAGE = "⚠️ Não consegui fazer essa consulta agora. Tente de novo em instantes."

_BASE_TITLES = {
    "mais_saem": "com as dezenas que mais saíram",
    "menos_saem": "com as dezenas que menos saíram",
    "mais_atrasadas": "com as dezenas mais atrasadas",
    "padrao_lotoia": "pelo padrão da LotoIA",
}
# Mensagens curtas que já têm resposta no bot, como "10", "5 jogos", "3x15d" ou "RESULTADO 3860".
_BOT_COMMAND = re.compile(
    r"\d+|\d{1,2} ?jogos?|\d{1,2} ?x ?\d{2} ?d?|resultados?(?: \d+)?|menu|(?:já )?paguei", re.IGNORECASE
)
# O que a pessoa escreveu com todas as letras vale mais do que a leitura do Gemini.
_SAID = r"(?:sa[eií]\w*|frequent\w*|sortead\w*|repet\w*|aparec\w*)"
_MOST = re.compile(rf"\bmais (?:vezes )?(?:se )?(?:foram |s[ãa]o )?{_SAID}|\bquentes\b", re.IGNORECASE)
_LEAST = re.compile(rf"\bmenos (?:vezes )?(?:se )?(?:foram |s[ãa]o )?{_SAID}|\bfri[ao]s\b", re.IGNORECASE)
_LATE = re.compile(r"\batrasad[ao]s?\b", re.IGNORECASE)
_NEGATED = re.compile(r"\b(?:n[ãa]o|sem|evit\w*|exceto|menos (?:as|os)|tir\w*|exclu\w*)\b", re.IGNORECASE)
_WINDOW = re.compile(
    r"\b[úu]ltim[ao]s (\d{1,4})\b(?! (?:dezenas|n[úu]meros|jogos))|\b(\d{1,4}) [úu]ltim[ao]s\b", re.IGNORECASE
)
_CONTEST = re.compile(r"\bconcurso\W{0,3}(?:n[º°o.]*\s*)?(\d{1,5})\b", re.IGNORECASE)
_LAST_CONTEST = re.compile(r"\b[úu]ltim[ao] (?:concurso|resultado|sorteio)\b", re.IGNORECASE)
# Só estas frases dependem da pergunta anterior; uma pergunta completa não pode herdar o ano ou o dia dela.
_CONTINUES = re.compile(
    r"^e\b|\b(?:mesm[oa]s?|isso|disso|tamb[ée]m|[dn]?eles?|[dn]?elas?)\b"
    r"|\b[dn]?ess[ea]s?\b(?!\s+(?:jogos?|cart\w+|volantes?|resultados?|combina\w+))",
    re.IGNORECASE,
)
_SHORT = re.compile(r"^(?:em|n?[oa]s?|d[eoa]s?|com|sem|s[óo]|desde|at[ée]|[úu]ltim[oa]s|\d+)\b", re.IGNORECASE)
_ASKS = re.compile(r"\b(?:qua(?:l|is)|quant[oa]s?|quando|quem|jogos?|cart\w+|dezenas?|resultados?)\b", re.IGNORECASE)
_BASE_LINE = re.compile(
    r"^(?:Todos os|Últimos|Concursos? \d|Até o concurso|Lidos todos|Banco:).*", re.MULTILINE
)
# Uma recusa explicada com termos de programação não ajuda quem perguntou.
_TECHNICAL = re.compile(
    r"\b(?:sql\w*|consultas?|quer(?:y|ies)|tabelas?|linguagem|c[óo]digo|desempenho|performance|banco de dados)\b", re.IGNORECASE
)
_last_question: tuple[datetime, str] | None = None
# Jogos da última resposta com dezenas inteiras, e o concurso de onde vieram; é a eles que "esse jogo" se refere.
_last_cards: tuple[datetime, tuple[tuple[int, ...], ...], int] | None = None
# Concursos olhados na última resposta, para quem pergunta qual foi a base.
_last_base = ""


def is_owner(phone: str) -> bool:
    return bool(set(phone_lookup_candidates(phone)) & set(phone_lookup_candidates(OWNER_WHATSAPP)))


def is_bot_command(text: str) -> bool:
    plain = " ".join(str(text or "").replace("*", "").split()).strip("!?. ")
    return (
        not plain
        or _BOT_COMMAND.fullmatch(plain) is not None
        or is_greeting(plain)
        or is_trial_request(plain)
        or is_subscribe_request(plain)
    )


def with_written_words(request: dict[str, Any], text: str) -> dict[str, Any]:
    """Põe no pedido a base, a ordem e a janela escritas na frase, mesmo que o Gemini as tenha perdido."""
    plain = " ".join(text.split())
    found = dict(request)
    window = _WINDOW.search(plain)
    if window:
        found["concursos"] = int(window[1] or window[2])
    named = [
        (base, order)
        for pattern, base, order in (
            (_MOST, "mais_saem", "mais"),
            (_LEAST, "menos_saem", "menos"),
            (_LATE, "mais_atrasadas", None),
        )
        if pattern.search(plain)
    ]
    # Com duas ideias na frase ou uma negação, só o Gemini sabe separar.
    if len(named) == 1 and not _NEGATED.search(plain):
        base, order = named[0]
        if found.get("consulta") == "gerar_jogos":
            found["base"] = base
        elif found.get("consulta") == "frequencia" and order:
            found["ordem"] = order
    return _with_written_card(found, text)


def _with_written_card(request: dict[str, Any], text: str) -> dict[str, Any]:
    """O cartão a analisar é o que está escrito, não o que o Gemini copiou."""
    found = dict(request)
    if found.get("consulta") != "analisar_cartao":
        return found
    card = written_card(text)
    if card:
        found["dezenas"] = card
    contest = _CONTEST.search(text)
    if contest:
        found["concurso"] = int(contest[1])
    elif _LAST_CONTEST.search(text):
        found["ultimo"] = True
    return found


def continues_previous(text: str) -> bool:
    """Se a frase só se entende com a pergunta anterior, como "e em 2024?"."""
    plain = " ".join(text.split())
    short = len(plain.split()) <= 5 and _SHORT.search(plain) and not _ASKS.search(plain)
    return bool(short) or _CONTINUES.search(plain) is not None


def answer_owner(
    text: str,
    *,
    db_path: Path,
    reader: Callable[..., dict[str, Any]] = read_question,
    writer: Callable[..., dict[str, Any]] = write_sql,
) -> str:
    """Resposta pronta para o WhatsApp. Nunca levanta erro: o bot não pode parar por causa disto."""
    global _last_question, _last_base
    now = datetime.now(UTC)
    fresh = _last_question is not None and now - _last_question[0] < FOLLOW_UP_TTL
    previous = _last_question[1] if _last_question and fresh and continues_previous(text) else ""
    base = _last_base if fresh else ""
    try:
        question = read_game_question(text, following=_fresh_cards() is not None)
        if question:
            logger.info("OWNER_GAME_QUESTION used=%s", question)
            message = _game_question(question, base, db_path)
        elif groups := read_group_question(text):
            logger.info("OWNER_GROUP_QUESTION used=%s", groups)
            message = _group_question(groups, db_path)
        elif asks_never_drawn(text):
            message = answer_never_drawn(ContestHistory.build(load_draws_from_database(db_path)))
        elif pattern := read_pattern_question(text):
            logger.info("OWNER_PATTERN_QUESTION used=%s", pattern)
            message = answer_pattern_question(ContestHistory.build(load_draws_from_database(db_path)), pattern)
        else:
            read = reader(text, previous=previous)
            request = with_written_words(read, text)
            logger.info("OWNER_QUERY read=%s used=%s", read, request)
            query = request.get("consulta")
            if query == "padrao" and names_a_value(text):
                query = "livre"  # A tabela dos valores mais comuns pode nem trazer o valor pedido.
            groups = _groups_read(request, text, previous) if query == "grupos" else None
            if groups:
                message = _group_question(groups, db_path)
            elif query in {"livre", "grupos"} or (query == "ja_saiu" and has_condition(text)):
                message = _free_query(text, previous, writer, db_path)
            elif query == "ja_saiu":
                message = _game_question(_question_read(request, text), base, db_path)
            else:
                message = build_answer(request, db_path=db_path)
    except (GeminiError, ValueError) as exc:
        return f"⚠️ {exc}"
    except Exception as exc:  # noqa: BLE001 - fronteira do WhatsApp
        logger.exception("OWNER_QUERY_ERROR error=%s", exc)
        return FAILED_MESSAGE
    # "e a 14?" seguido de "e a 15?" ainda depende da primeira pergunta.
    _last_question = (now, f"{previous} {text}".strip()[-400:])
    looked = _BASE_LINE.search(message)
    _last_base = looked[0] if looked else ""
    return message


def _groups_read(request: dict[str, Any], text: str, previous: str) -> GroupQuestion | None:
    """Pergunta sobre grupos que só o Gemini reconheceu, como "e de 14?", que segue com o período da anterior."""
    groups = read_group_question(text, size=_integer(request, "tamanho"))
    if groups is None:
        return None
    before = read_group_question(previous) if previous and not has_period(groups) else None
    if before:
        return replace(before, size=groups.size, quantity=groups.quantity or before.quantity)
    if previous and has_condition(previous) and not has_period(groups):
        return None  # A condição da pergunta anterior continua valendo e só a consulta livre a entende.
    return groups


def _group_question(question: GroupQuestion, db_path: Path) -> str:
    return answer_group_question(ContestHistory.build(load_draws_from_database(db_path)), question)


def _question_read(request: dict[str, Any], text: str) -> GameQuestion:
    """Pergunta sobre um jogo que só o Gemini reconheceu; o que está escrito continua valendo mais."""
    question = read_game_question(text, following=True, asked=True) or GameQuestion("geral")
    if question.card or question.contest or question.checked or question.latest:
        return question
    numbers, contest = _numbers(request, "dezenas"), _integer(request, "concurso")
    if len(numbers) == DRAW_SIZE:
        return replace(question, card=tuple(numbers))
    # Um concurso que só serve de limite na frase não é o do jogo.
    return replace(question, contest=contest) if contest and not question.until else question


def _game_question(question: GameQuestion, base: str, db_path: Path) -> str:
    if question.aspect == "base" and base:
        return f"🗂️ A última resposta usou esta base:\n{base}"
    past = ContestHistory.build(load_draws_from_database(db_path))
    request = {"dezenas": question.card, "concurso": question.contest, "ultimo": question.latest}
    cards, contest = _cards_asked(past, request)
    prizes = load_prize_rows(db_path) if question.aspect == "premio" else ()
    message = answer_game_question(past, cards, question, contest=contest, prizes=prizes)
    _remember_cards(cards, contest)
    return message


def build_answer(request: dict[str, Any], *, db_path: Path) -> str:
    query = request.get("consulta")
    if query not in QUERIES or query == "ajuda":
        return HELP_MESSAGE
    if query == "proximo_concurso":
        return _next_contest(db_path)
    past = ContestHistory.build(load_draws_from_database(db_path))
    if query == "resultado":
        return _result(past, _integer(request, "concurso"), db_path)
    if query == "ciclo":
        return _cycle(past)
    if query == "ja_saiu":
        return _game_question(_question_read(request, ""), "", db_path)
    if query == "analisar_cartao":
        cards, contest = _cards_asked(past, request)
        return _card(past, cards[0], contest)
    window = min(_integer(request, "concursos") or len(past.draws), len(past.draws))
    if query == "padrao":
        return _pattern(past, request.get("padrao"), window)
    if query == "gerar_jogos":
        return _games(past, request, window, db_path)
    if query == "dezenas":
        return _chosen_numbers(past, _numbers(request, "dezenas"), window)
    size = min(_integer(request, "quantidade") or DEFAULT_LIST, TOTAL_NUMBERS)
    if query == "atraso":
        return _delays(past, size)
    return _frequency(past, window, size, least=request.get("ordem") == "menos")


def _remember_cards(cards: Sequence[Sequence[int]], contest: int = 0) -> None:
    global _last_cards
    _last_cards = (datetime.now(UTC), tuple(tuple(sorted(card)) for card in cards), contest)


def _fresh_cards() -> tuple[tuple[tuple[int, ...], ...], int] | None:
    if _last_cards and datetime.now(UTC) - _last_cards[0] < FOLLOW_UP_TTL:
        return _last_cards[1], _last_cards[2]
    return None


def _cards_asked(past: ContestHistory, request: dict[str, Any]) -> tuple[list[tuple[int, ...]], int]:
    """O jogo escrito, o do concurso citado, o da última resposta ou, sem nada disso, o último resultado.

    Vem com o concurso de onde o jogo saiu, ou zero.
    """
    numbers = _numbers(request, "dezenas")
    if numbers:
        return [parse_card(" ".join(map(str, numbers)))], _integer(request, "concurso")
    contest = _integer(request, "concurso")
    if contest:
        position = past.position(contest)
        if position is None:
            raise ValueError(f"O concurso {contest} não está no banco. O último é o {past.draws[-1].contest}.")
        return [tuple(sorted(past.draws[position].numbers))], contest
    fresh = _fresh_cards()
    if fresh and not request.get("ultimo"):
        return list(fresh[0]), fresh[1]
    return [tuple(sorted(past.draws[-1].numbers))], past.draws[-1].contest


def _integer(request: dict[str, Any], key: str) -> int:
    """Zero quando a pessoa não disse ou o valor não serve."""
    value = request.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def _numbers(request: dict[str, Any], key: str) -> list[int]:
    numbers = sorted({n for n in request.get(key) or [] if isinstance(n, int)})
    if any(not 1 <= n <= TOTAL_NUMBERS for n in numbers):
        raise ValueError("As dezenas da Lotofácil vão de 01 a 25.")
    return numbers


def _percent(share: float) -> str:
    return f"{share * 100:.1f}%".replace(".", ",")


def _period(past: ContestHistory, window: int) -> str:
    first, last = past.draws[-window].contest, past.draws[-1].contest
    if window == 1:
        return f"Concurso {last}"
    if window == len(past.draws):
        return f"Todos os {window} concursos, até o {last}"
    return f"Últimos {window} concursos ({first} a {last})"


def _frequency(past: ContestHistory, window: int, size: int, *, least: bool) -> str:
    rows = sorted(past.number_stats(window), key=lambda r: (r.count if least else -r.count, r.number))
    title = "menos" if least else "mais"
    heading = f"As {size} dezenas que {title} saíram" if size > 1 else f"A dezena que {title} saiu"
    return "\n".join(
        [f"📊 *{heading}*", _period(past, window), ""]
        + [f"*{r.number:02d}*: {_times(r.count)} ({_percent(r.share)})" for r in rows[:size]]
    )


def _delays(past: ContestHistory, size: int) -> str:
    rows = sorted(past.number_stats(len(past.draws)), key=lambda r: (-r.delay, r.number))
    late = [r for r in rows if r.delay][:size]
    return "\n".join(
        ["⏳ *Dezenas mais atrasadas*", f"Até o concurso {past.draws[-1].contest}", ""]
        + [f"*{r.number:02d}*: {r.delay} {'concurso' if r.delay == 1 else 'concursos'} sem sair" for r in late]
    )


def _chosen_numbers(past: ContestHistory, numbers: list[int], window: int) -> str:
    if not numbers:
        return HELP_MESSAGE
    rows = {r.number: r for r in past.number_stats(window)}
    lines = []
    for number in numbers:
        row = rows[number]
        delay = "saiu no último" if not row.delay else f"atraso de {row.delay}"
        lines.append(f"*{number:02d}*: {_times(row.count)} ({_percent(row.share)}), {delay}")
    return "\n".join(["🔎 *Dezenas pedidas*", _period(past, window), "", *lines])


def _open_contest(db_path: Path) -> int | None:
    try:
        return resolve_open_contest(db_path)
    except Exception as exc:  # noqa: BLE001 - os jogos chegam mesmo sem o concurso
        logger.exception("OWNER_OPEN_CONTEST_ERROR error=%s", exc)
        return None


def _save_games(cards: Sequence[Sequence[int]], base: str, contest: int | None, db_path: Path) -> str:
    """Grava como lote do painel, que se confere sozinho quando sai o resultado do concurso."""
    try:
        if contest is None:
            raise RuntimeError("concurso aberto não encontrado")
        event = GenerationEventRepository(db_path).insert(
            lead_id=None,
            generated_games=[{"numbers": list(card)} for card in cards],
            ml_enabled=False,
            seed=0,
            strategy=f"owner_whatsapp_{base}",
            ranking_score=0.0,
            execution_time_ms=0.0,
            target_contest=contest,
            origin="owner_whatsapp",
            generation_mode=f"owner_whatsapp_{base}",
            context={"source": "owner_whatsapp", "base": base, "target_contest": contest},
        )
    except Exception as exc:  # noqa: BLE001 - os jogos chegam mesmo se a gravação falhar
        logger.exception("OWNER_GAMES_SAVE_ERROR error=%s", exc)
        return "⚠️ Não consegui salvar estes jogos para a conferência. Peça de novo daqui a pouco."
    return f"✅ Salvos no lote {event['id']} do painel, para a conferência do concurso {contest}."


def _games(past: ContestHistory, request: dict[str, Any], window: int, db_path: Path) -> str:
    asked = _integer(request, "quantidade") or 1
    count = min(asked, MAX_GAMES)
    fixed, excluded = _numbers(request, "dezenas"), _numbers(request, "excluir")
    base = request.get("base") if request.get("base") in BASES else ""
    unsaid = not base
    base = base or "padrao_lotoia"
    if base == "padrao_lotoia" and (fixed or excluded):
        base = "mais_saem"  # O gerador da LotoIA não aceita dezenas fixas; o título diz a base usada.
    contest = _open_contest(db_path)
    known = saved_cards(contest, db_path)
    skipped = 0
    if base == "padrao_lotoia":
        def generate(missing: int) -> list[dict[str, Any]]:
            return generate_ranked_games(
                total_games=missing, seed=random.randint(1, 999999), ml_enabled=False, batch_label=BATCH_LABEL
            )

        cards = [card_of(game) for game in new_games(generate, count, known)]
        period = f"Lidos todos os concursos até o {past.draws[-1].contest}"
    else:
        rows = past.number_stats(window)
        if base == "mais_atrasadas":
            scores = {r.number: r.delay for r in rows}
            period = f"Até o concurso {past.draws[-1].contest}"
        else:
            sign = 1 if base == "mais_saem" else -1
            scores = {r.number: sign * r.count for r in rows}
            period = _period(past, window)
        cards = frequency_cards(scores, count, fixed=fixed, excluded=excluded, known=known)
        first = frequency_cards(scores, count, fixed=fixed, excluded=excluded)
        skipped = len(set(first) & known)
        if not cards:
            return f"⚠️ Todos os jogos possíveis com esse pedido já estão salvos para o concurso {contest}."
    label = "Jogo" if len(cards) == 1 else f"{len(cards)} jogos"
    lines = [f"🎯 *{label} {_BASE_TITLES[base]}*", period]
    if fixed:
        lines.append(f"Fixas: {_join(fixed)}")
    if excluded:
        lines.append(f"Fora: {_join(excluded)}")
    lines.append("")
    lines += [f"Jogo {index:02d}:\n{_join(card)}" for index, card in enumerate(cards, start=1)]
    lines.append("")
    if unsaid and base == "padrao_lotoia":
        lines.append("Não identifiquei uma base no pedido, então usei o padrão da LotoIA.")
    if skipped:
        lines.append(
            f"Troquei {skipped} {'jogo que já estava salvo' if skipped == 1 else 'jogos que já estavam salvos'} "
            f"para o concurso {contest} pelos próximos da lista."
        )
    if len(cards) < count:
        lines.append(f"Só {'havia 1 jogo novo' if len(cards) == 1 else f'havia {len(cards)} jogos novos'} com esse pedido.")
    if asked > MAX_GAMES:
        lines.append(f"Por aqui monto até {MAX_GAMES} jogos por vez.")
    if _integer(request, "tamanho") not in (0, DRAW_SIZE):
        lines.append(f"Por aqui os jogos saem só com {DRAW_SIZE} dezenas.")
    _remember_cards(cards)
    lines.append(_save_games(cards, base, contest, db_path))
    return "\n".join(lines)


def _result(past: ContestHistory, contest: int, db_path: Path) -> str:
    position = past.position(contest) if contest else len(past.draws) - 1
    if position is None:
        return f"O concurso {contest} não está no banco. O último é o {past.draws[-1].contest}."
    draw = past.draws[position]
    _remember_cards([draw.numbers], draw.contest)
    prizes = load_contest_prizes(db_path, contests=[draw.contest])[draw.contest]
    lines = [f"🍀 *Concurso {draw.contest}*", str(draw.date), "", _join(draw.numbers)]
    if prizes:
        lines += ["", *(f"{hits} acertos: {format_brl(prizes[hits])}" for hits in sorted(prizes, reverse=True))]
    return "\n".join(lines)


def _cycle(past: ContestHistory) -> str:
    cycle = past.cycles[-1]
    if not cycle.missing:
        return (
            f"🔄 *Ciclo das dezenas*\nO ciclo fechou no concurso {cycle.last_contest}, "
            f"depois de {cycle.length} concursos. O próximo concurso abre um novo."
        )
    return (
        f"🔄 *Ciclo das dezenas*\nAberto no concurso {cycle.first_contest}, "
        f"com {cycle.length} {'concurso' if cycle.length == 1 else 'concursos'} até o {cycle.last_contest}.\n\n"
        f"Faltam sair: {_join(cycle.missing)}"
    )


def _pattern(past: ContestHistory, key: Any, window: int) -> str:
    if key not in QUERY_LABELS:
        return HELP_MESSAGE
    rows = past.pattern_values(key, window)[:PATTERN_ROWS]
    return "\n".join(
        [f"📐 *{QUERY_LABELS[key]}*", _period(past, window), "", "Os valores mais comuns:"]
        + [f"*{r.value}*: {_times(r.count)} ({_percent(r.share)})" for r in rows]
    )


def _card(past: ContestHistory, card: tuple[int, ...], contest: int) -> str:
    _remember_cards([card], contest)
    reading = past.read_card(card, learn_official_patterns(past.draws))
    outside = [check for check in reading.checks if not check.inside]
    lines = [f"🧾 *Seu cartão de {len(card)} dezenas*", _join(card), ""]
    lines.append(f"Padrões dentro do normal: {len(reading.checks) - len(outside)} de {len(reading.checks)}")
    lines += [f"• {c.label}: {c.value} (normal de {c.low} a {c.high})" for c in outside]
    lines += ["", f"Se tivesse jogado nos {len(past.draws)} concursos:"]
    lines += [f"{hits} acertos: {_times(count)}" for hits, count in sorted(reading.past_hits.items(), reverse=True)]
    return "\n".join(lines)


# "Concurso que não está em premios" daria sempre zero: a faixa sem ganhador também tem linha.
_MISSING_PRIZE_ROW = re.compile(
    r"\bnot\s+(?:in|exists)\s*\([^()]*\bpremios\b|\bleft\b.*\bpremios\b.*\bconcurso\s+is\s+null\b", re.I | re.S
)


def _free_query(text: str, previous: str, writer: Callable[..., dict[str, Any]], db_path: Path) -> str:
    """Pergunta fora da lista: o Gemini monta a consulta e ela roda só na cópia dos sorteios."""
    past = ContestHistory.build(load_draws_from_database(db_path))
    prizes = load_prize_rows(db_path)
    fresh = _fresh_cards()
    shown = _join(fresh[0][0]) if fresh and len(fresh[0]) == 1 else ""
    failed: tuple[str, str] | None = None
    with closing(build_sandbox(past, prizes)) as base:
        for _ in range(2):
            plan = writer(text, previous=previous, shown=shown, failed=failed)
            sql = str(plan.get("sql") or "").strip()
            about = _free_words(plan.get("calculo"))[:300]
            if not sql:
                clear = about and not _TECHNICAL.search(about)
                reason = f"\n{about}" if clear else "\nTente perguntar de outro jeito, com mais detalhes."
                return f"Não consigo responder isso com os resultados dos concursos.{reason}"
            try:
                if _MISSING_PRIZE_ROW.search(sql):
                    raise SandboxError(
                        "premios tem linha mesmo quando ninguém acertou. Use concursos.acumulou ou ganhadores = 0."
                    )
                result = run_query(base, sql, limit=FREE_ROWS)
            except SandboxError as exc:
                logger.warning("OWNER_FREE_QUERY_FAILED error=%s sql=%s", exc, sql[:1000])
                failed = (sql, str(exc))
                continue
            logger.info("OWNER_FREE_QUERY sql=%s rows=%s", sql[:1000], len(result.rows))
            title = _free_words(plan.get("titulo"))[:80] or "Resultado"
            return _free_answer(title, about, result, past, prizes)
    return "Não consegui montar essa conta. Tente perguntar de outro jeito, com mais detalhes."


def _free_value(column: str, value: Any) -> str:
    name = column.lower()
    if value is None:
        return "sem valor" if "valor" in name or "premio" in name else "sem dado"
    if isinstance(value, int | float):
        if "valor" in name or "premio" in name:
            return format_brl(float(value))
        if "percent" in name:
            return f"{value:.1f}%".replace(".", ",")
        if re.fullmatch(r"dezena(?:_?\d+)?", name) and float(value).is_integer():
            return f"{int(value):02d}"
        if isinstance(value, float) and not value.is_integer():
            return f"{value:.2f}".replace(".", ",")
        return str(int(value))
    text = str(value)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return f"{text[8:]}/{text[5:7]}/{text[:4]}"
    return text[:200]


def _free_name(column: str, value: Any) -> str:
    """Nome da coluna; "07 10" numa coluna "dezena" é uma dupla."""
    if column.lower() in {"dezena", "dezenas"} and re.fullmatch(r"\d{1,2}(?:\D+\d{1,2})+", str(value)):
        count = len(re.findall(r"\d+", str(value)))
        return {2: "dupla", 3: "trio", 4: "quadra", 5: "quina"}.get(count, "dezenas")
    return column.replace("_", " ")


def _free_words(text: Any) -> str:
    """Texto do Gemini numa linha só, com o erro que ele já cometeu corrigido."""
    plain = " ".join(str(text or "").replace("*", "").split())
    return re.sub(r"\b(s)ortid([ao]s?)\b", r"\1ortead\2", plain, flags=re.IGNORECASE)


def _free_answer(
    title: str, about: str, result: SandboxResult, past: ContestHistory, prizes: Sequence[tuple[int, int, float, int]]
) -> str:
    lines = [f"🧮 *{title}*", ""]
    for row in result.rows:
        lines.append(
            "• "
            + ", ".join(
                f"{_free_name(column, value)}: *{_free_value(column, value)}*"
                for column, value in zip(result.columns, row, strict=True)
            )
        )
    if not result.rows:
        lines.append("Nenhum concurso atende a esse pedido.")
    if result.truncated:
        lines.append(f"Mostrei só as {FREE_ROWS} primeiras linhas.")
    lines += ["", f"Como calculei: {about or 'não informado'}", f"Banco: concursos até o {past.draws[-1].contest}."]
    if "premios" in result.tables:
        contests = {row[0] for row in prizes}
        if len(contests) < len(past.draws):
            lines.append(
                f"⚠️ Só {len(contests)} dos {len(past.draws)} concursos têm prêmio gravado"
                + (f", entre o {min(contests)} e o {max(contests)}." if contests else ".")
            )
    lines.append("_Conta montada por IA, pode ter erro. Confira se o cálculo é o que você pediu._")
    return "\n".join(lines)


def _next_contest(db_path: Path) -> str:
    now = datetime.now(UTC)
    contest, closed_draw = next_contest(db_path, now)
    draw = closed_draw or next_open_draw(now)
    when = draw.astimezone(SAO_PAULO)
    closes = bets_close(draw).astimezone(SAO_PAULO)
    lines = [f"📅 *Concurso {contest}*" if contest else "📅 *Próximo concurso*"]
    lines.append(f"Sorteio: {when:%d/%m/%Y às %H:%M} (horário de Brasília)")
    lines.append("Apostas encerradas" if closes <= now else f"Apostas até {closes:%d/%m às %H:%M}")
    return "\n".join(lines)
