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
from lotoia.clients.gemini_reader import BASES, QUERIES, GeminiError, read_question, write_sql
from lotoia.clients.interactive_menu import is_greeting
from lotoia.clients.phone_utils import phone_lookup_candidates
from lotoia.clients.subscription import is_subscribe_request
from lotoia.data.loader import load_draws_from_database
from lotoia.generator.engine import generate_ranked_games
from lotoia.governance.lei15_core_002_sovereign import BATCH_LABEL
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
    "• Qual dupla mais saiu nas segundas de 2026?"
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
_MOST = re.compile(rf"\bmais (?:vezes )?(?:foram |s[ãa]o )?{_SAID}|\bquentes\b", re.IGNORECASE)
_LEAST = re.compile(rf"\bmenos (?:vezes )?(?:foram |s[ãa]o )?{_SAID}|\bfri[ao]s\b", re.IGNORECASE)
_LATE = re.compile(r"\batrasad[ao]s?\b", re.IGNORECASE)
_NEGATED = re.compile(r"\b(?:n[ãa]o|sem|evit\w*|exceto|menos (?:as|os)|tir\w*|exclu\w*)\b", re.IGNORECASE)
_WINDOW = re.compile(
    r"\b[úu]ltim[ao]s (\d{1,4})\b(?! (?:dezenas|n[úu]meros|jogos))|\b(\d{1,4}) [úu]ltim[ao]s\b", re.IGNORECASE
)
# Um jogo escrito ou colado: 15 dezenas ou mais na mesma linha. Datas e prêmios ficam em outras linhas.
_WRITTEN_CARD = re.compile(r"(?<![\d/.,])\d{1,2}(?:[ \t,;.\-]+\d{1,2}){14,}(?![\d/])")
_CONTEST = re.compile(r"\bconcurso\W{0,3}(?:n[º°o.]*\s*)?(\d{1,5})\b", re.IGNORECASE)
_LAST_CONTEST = re.compile(r"\b[úu]ltim[ao] (?:concurso|resultado|sorteio)\b", re.IGNORECASE)
_ALREADY = re.compile(
    r"\bj[áa]\s+(?:tinham?\s+|havia\s+|foi\s+|foram\s+)?(?:sa[íi]\w*|sortead\w*|repeti\w*|deu)\b", re.IGNORECASE
)
_WHOLE_CARD = re.compile(
    r"\b(?:ess[ea]s?|est[ea]s?)\s+(?:mesm[oa]s?\s+)?(?:jogos?|cart(?:ão|ao|ões|oes)|resultado|combina\w+|dezenas|n[úu]meros)\b"
    r"|\bmesm[oa]s\s+(?:15\s+)?(?:dezenas|n[úu]meros)\b|\bmesmo\s+(?:jogo|resultado)\b",
    re.IGNORECASE,
)
_last_question: tuple[datetime, str] | None = None
# Jogos da última resposta com dezenas inteiras; é a eles que "esse jogo" se refere.
_last_cards: tuple[datetime, tuple[tuple[int, ...], ...]] | None = None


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


def written_card(text: str) -> list[int]:
    """As dezenas de um jogo escrito ou colado na mensagem; vazio quando não há um."""
    for match in _WRITTEN_CARD.finditer(text):
        numbers = [int(token) for token in re.findall(r"\d+", match[0])]
        if len(set(numbers)) == len(numbers) and all(1 <= n <= TOTAL_NUMBERS for n in numbers):
            return sorted(numbers)
    return []


def _with_written_card(request: dict[str, Any], text: str) -> dict[str, Any]:
    """Lê aqui o jogo colado e reconhece "já saiu antes?", que não pode depender só do Gemini."""
    found = dict(request)
    card = written_card(text)
    few_numbers = (
        found.get("consulta") == "dezenas" and 0 < len(found.get("dezenas") or []) < DRAW_SIZE
    ) or (found.get("consulta") == "livre" and re.search(r"(?<![\d/])\d{1,2}(?![\d/])", text) is not None)
    if _ALREADY.search(text) and (card or (_WHOLE_CARD.search(text) and not few_numbers)):
        found["consulta"] = "ja_saiu"
    if found.get("consulta") not in {"ja_saiu", "analisar_cartao"}:
        return found
    if card:
        found["dezenas"] = card
    contest = _CONTEST.search(text)
    if contest:
        found["concurso"] = int(contest[1])
    elif _LAST_CONTEST.search(text):
        found["ultimo"] = True
    return found


def answer_owner(
    text: str,
    *,
    db_path: Path,
    reader: Callable[..., dict[str, Any]] = read_question,
    writer: Callable[..., dict[str, Any]] = write_sql,
) -> str:
    """Resposta pronta para o WhatsApp. Nunca levanta erro: o bot não pode parar por causa disto."""
    global _last_question
    now = datetime.now(UTC)
    previous = _last_question[1] if _last_question and now - _last_question[0] < FOLLOW_UP_TTL else ""
    try:
        read = reader(text, previous=previous)
        request = with_written_words(read, text)
        logger.info("OWNER_QUERY read=%s used=%s", read, request)
        if request.get("consulta") == "livre":
            message = _free_query(text, previous, writer, db_path)
        else:
            message = build_answer(request, db_path=db_path)
    except (GeminiError, ValueError) as exc:
        return f"⚠️ {exc}"
    except Exception as exc:  # noqa: BLE001 - fronteira do WhatsApp
        logger.exception("OWNER_QUERY_ERROR error=%s", exc)
        return FAILED_MESSAGE
    _last_question = (now, text)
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
    if query in {"analisar_cartao", "ja_saiu"}:
        cards = _cards_asked(past, request)
        if query == "ja_saiu":
            return _already_drawn(past, cards, _integer(request, "concurso"))
        return _card(past, cards[0])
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


def _remember_cards(cards: Sequence[Sequence[int]]) -> None:
    global _last_cards
    _last_cards = (datetime.now(UTC), tuple(tuple(sorted(card)) for card in cards))


def _cards_asked(past: ContestHistory, request: dict[str, Any]) -> list[tuple[int, ...]]:
    """O jogo escrito, o do concurso citado, o da última resposta ou, sem nada disso, o último resultado."""
    numbers = _numbers(request, "dezenas")
    if numbers:
        return [parse_card(" ".join(map(str, numbers)))]
    contest = _integer(request, "concurso")
    if contest:
        position = past.position(contest)
        if position is None:
            raise ValueError(f"O concurso {contest} não está no banco. O último é o {past.draws[-1].contest}.")
        return [tuple(sorted(past.draws[position].numbers))]
    if not request.get("ultimo") and _last_cards and datetime.now(UTC) - _last_cards[0] < FOLLOW_UP_TTL:
        return list(_last_cards[1])
    return [tuple(sorted(past.draws[-1].numbers))]


def _already_drawn(past: ContestHistory, cards: Sequence[tuple[int, ...]], contest: int) -> str:
    """Compara cada jogo com todos os concursos. O próprio concurso perguntado não conta como repetição."""
    one = len(cards) == 1
    lines = ["🔁 *Esse jogo já saiu?*" if one else "🔁 *Esses jogos já saíram?*", _period(past, len(past.draws))]
    for index, card in enumerate(cards, start=1):
        hits = {draw.contest: len(set(card) & set(draw.numbers)) for draw in past.draws}
        same = [number for number, value in hits.items() if value == DRAW_SIZE]
        # Sem o número do concurso, o jogo do último resultado é ele mesmo.
        own = contest if contest in same else past.draws[-1].contest if past.draws[-1].contest in same else 0
        before = [number for number in same if number != own]
        lines += ["", *([] if one else [f"Jogo {index:02d}:"]), _join(card), ""]
        if before:
            listed = ", ".join(map(str, before[-5:]))
            lines.append(f"Sim, saiu {_times(len(before))}: {'concurso' if len(before) == 1 else 'concursos'} {listed}.")
            if own:
                lines.append(f"Além do próprio concurso {own}.")
            continue
        lines.append(f"Não. Só saiu no próprio concurso {own}." if own else "Não, nunca saiu.")
        others = {number: value for number, value in hits.items() if number != own}
        if others:
            best = max(others.values())
            close = [number for number, value in others.items() if value == best]
            lines.append(
                f"O mais perto foram {best} dezenas iguais, {_times(len(close))}"
                f"{', a última' if len(close) > 1 else ','} no concurso {close[-1]}."
            )
    _remember_cards(cards)
    return "\n".join(lines)


def _integer(request: dict[str, Any], key: str) -> int:
    """Zero quando a pessoa não disse ou o valor não serve."""
    value = request.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def _numbers(request: dict[str, Any], key: str) -> list[int]:
    numbers = sorted({n for n in request.get(key) or [] if isinstance(n, int)})
    if any(not 1 <= n <= TOTAL_NUMBERS for n in numbers):
        raise ValueError("As dezenas da Lotofácil vão de 01 a 25.")
    return numbers


def _join(numbers: Sequence[int]) -> str:
    return " ".join(f"{number:02d}" for number in sorted(numbers))


def _percent(share: float) -> str:
    return f"{share * 100:.1f}%".replace(".", ",")


def _times(count: int) -> str:
    return "1 vez" if count == 1 else f"{count} vezes"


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


def _save_games(cards: Sequence[Sequence[int]], base: str, db_path: Path) -> str:
    """Grava como lote do painel, que se confere sozinho quando sai o resultado do concurso."""
    try:
        contest = resolve_open_contest(db_path)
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
    if base == "padrao_lotoia":
        games = generate_ranked_games(
            total_games=count, seed=random.randint(1, 999999), ml_enabled=False, batch_label=BATCH_LABEL
        )
        cards = [
            tuple(game.get("cartao_validado_lei15a") or game.get("numbers") or game["final_card_numbers"])
            for game in games
        ]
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
        cards = frequency_cards(scores, count, fixed=fixed, excluded=excluded)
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
    if asked > MAX_GAMES:
        lines.append(f"Por aqui monto até {MAX_GAMES} jogos por vez.")
    if _integer(request, "tamanho") not in (0, DRAW_SIZE):
        lines.append(f"Por aqui os jogos saem só com {DRAW_SIZE} dezenas.")
    _remember_cards(cards)
    lines.append(_save_games(cards, base, db_path))
    return "\n".join(lines)


def _result(past: ContestHistory, contest: int, db_path: Path) -> str:
    position = past.position(contest) if contest else len(past.draws) - 1
    if position is None:
        return f"O concurso {contest} não está no banco. O último é o {past.draws[-1].contest}."
    draw = past.draws[position]
    _remember_cards([draw.numbers])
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


def _card(past: ContestHistory, card: tuple[int, ...]) -> str:
    _remember_cards([card])
    reading = past.read_card(card, learn_official_patterns(past.draws))
    outside = [check for check in reading.checks if not check.inside]
    lines = [f"🧾 *Seu cartão de {len(card)} dezenas*", _join(card), ""]
    lines.append(f"Padrões dentro do normal: {len(reading.checks) - len(outside)} de {len(reading.checks)}")
    lines += [f"• {c.label}: {c.value} (normal de {c.low} a {c.high})" for c in outside]
    lines += ["", f"Se tivesse jogado nos {len(past.draws)} concursos:"]
    lines += [f"{hits} acertos: {_times(count)}" for hits, count in sorted(reading.past_hits.items(), reverse=True)]
    return "\n".join(lines)


def _free_query(text: str, previous: str, writer: Callable[..., dict[str, Any]], db_path: Path) -> str:
    """Pergunta fora da lista: o Gemini monta a consulta e ela roda só na cópia dos sorteios."""
    past = ContestHistory.build(load_draws_from_database(db_path))
    prizes = load_prize_rows(db_path)
    fresh = _last_cards and datetime.now(UTC) - _last_cards[0] < FOLLOW_UP_TTL
    shown = _join(_last_cards[1][0]) if fresh and len(_last_cards[1]) == 1 else ""
    failed: tuple[str, str] | None = None
    with closing(build_sandbox(past, prizes)) as base:
        for _ in range(2):
            plan = writer(text, previous=previous, shown=shown, failed=failed)
            sql = str(plan.get("sql") or "").strip()
            about = " ".join(str(plan.get("calculo") or "").split())[:300]
            if not sql:
                reason = f"\n{about}" if about else ""
                return f"Não consigo responder isso com os resultados dos concursos.{reason}"
            try:
                result = run_query(base, sql, limit=FREE_ROWS)
            except SandboxError as exc:
                logger.warning("OWNER_FREE_QUERY_FAILED error=%s sql=%s", exc, sql[:1000])
                failed = (sql, str(exc))
                continue
            logger.info("OWNER_FREE_QUERY sql=%s rows=%s", sql[:1000], len(result.rows))
            title = " ".join(str(plan.get("titulo") or "").replace("*", "").split())[:80] or "Resultado"
            return _free_answer(title, about, result, past, prizes)
    return "Não consegui montar essa conta. Tente perguntar de outro jeito, com mais detalhes."


def _free_value(column: str, value: Any) -> str:
    name = column.lower()
    if value is None:
        return "sem dado"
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


def _free_answer(
    title: str, about: str, result: SandboxResult, past: ContestHistory, prizes: Sequence[tuple[int, int, float, int]]
) -> str:
    names = [column.replace("_", " ") for column in result.columns]
    lines = [f"🧮 *{title}*", ""]
    for row in result.rows:
        lines.append(
            "• "
            + ", ".join(
                f"{name}: *{_free_value(column, value)}*"
                for name, column, value in zip(names, result.columns, row, strict=True)
            )
        )
    if not result.rows:
        lines.append("Nenhum concurso atende a esse pedido.")
    if result.truncated:
        lines.append(f"Mostrei só as {FREE_ROWS} primeiras linhas.")
    lines += ["", f"Como calculei: {about or 'não informado'}", f"Banco: concursos até o {past.draws[-1].contest}."]
    if "premios" in result.tables:
        contests = {row[0] for row in prizes}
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
