"""Perguntas do dono sobre um jogo inteiro: se já saiu, quantos acertos fez, qual prêmio teria.

A frase é lida aqui, sem o Gemini. O número de um concurso pode ser o do jogo ("o jogo do concurso 3867"),
o do sorteio a conferir ("esse jogo saiu no concurso 3826?") ou um limite ("até o 3866"); só o primeiro
muda o jogo da conversa.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from math import comb

from lotoia.statistics.contest_queries import ContestHistory
from lotoia.statistics.official_pattern_memory import DRAW_SIZE, TOTAL_NUMBERS
from lotoia.statistics.prize_value import format_brl

MAX_LISTED = 10
PrizeRows = Sequence[tuple[int, int, float, int]]

# Um jogo escrito ou colado: 15 dezenas ou mais na mesma linha. Datas e prêmios ficam em outras linhas.
_WRITTEN_CARD = re.compile(r"(?<![\d/.,])\d{1,2}(?:[ \t,;.\-]+\d{1,2}){14,}(?![\d/])")
_GAME = r"(?:jogos?|cart(?:ão|ao|ões|oes)|volantes?|resultados?|combina\w+)"
_NUMBERS = r"(?:(?:15\s+)?(?:dezenas|n[úu]meros))"
_CONTEST = r"(?:concurso\W{0,3}(?:n[º°o.]*\s*)?)"
_THIS = re.compile(
    rf"\b[dn]?(?:ess[ea]s?|est[ea]s?)\s+(?:mesm[oa]s?\s+)?(?:{_GAME}|(?P<numbers>{_NUMBERS}))\b"
    rf"|\bmesm[oa]s\s+{_NUMBERS}\b|\bmesmo\s+(?:jogo|resultado)\b",
    re.IGNORECASE,
)
# Linhas de uma resposta do bot colada junto com a pergunta.
_PASTED_CONTEST = re.compile(rf"^\W*(?:jogo\s+do\s+)?{_CONTEST}(\d{{1,5}})\W*$", re.IGNORECASE | re.MULTILINE)
_PASTED_LINE = re.compile(
    r"^\W*(?:\d{1,2} acertos: R\$.*|\d{2}/\d{2}/\d{4}|jogo(?: \d+)?:|esses? jogos? já sa[ií]\w*\?"
    r"|todos os \d+ concursos.*|n[ãa]o\. s[óo] saiu.*|o mais perto foram.*)\W*$",
    re.IGNORECASE | re.MULTILINE,
)
# Só apontam para um jogo quando a conversa já tem um.
_FOLLOW_UP = re.compile(
    r"\b[dn]?eles?\b|\b[dn]?ess[ea]\s+(?:mesm[oa]\s+)?(?:verifica\w+|confer[êe]ncia|consulta|diagn[óo]stico|an[áa]lise)\b",
    re.IGNORECASE,
)
_ORIGIN = re.compile(
    # "Jogo de 15 dezenas" fala do tamanho, não do concurso 15.
    rf"\b(?:{_GAME}|(?P<numbers>{_NUMBERS}))\s+d[oe]\s+{_CONTEST}?(\d{{1,5}})\b(?!\s+(?:dezenas|n[úu]meros|pontos|acertos))"
    rf"|\bpr[óo]prio\s+{_CONTEST}(\d{{1,5}})\b"
    r"|\bo\s+(\d{3,5})\s+(?:é|eh|e|foi|j[áa])\b",
    re.IGNORECASE,
)
_ANY_CONTEST = re.compile(rf"\b{_CONTEST}(\d{{1,5}})\b", re.IGNORECASE)
_LATEST = re.compile(r"\b[úu]ltim[ao] (?:concurso|resultado|sorteio)\b", re.IGNORECASE)
_CHECKED = re.compile(rf"\bn[oa]\s+(?:{_CONTEST}(\d{{1,5}})|(\d{{3,5}}))\b", re.IGNORECASE)
_UNTIL = re.compile(rf"\bat[ée]\s+o\s+{_CONTEST}?(\d{{1,5}})\b", re.IGNORECASE)
_BEFORE = re.compile(rf"\b(?:anterior(?:es)?\s+ao|antes\s+do)\s+{_CONTEST}?(\d{{1,5}})\b", re.IGNORECASE)
_LAST_N = re.compile(r"\b[úu]ltimos (\d{1,4})\b|\b(\d{1,4}) [úu]ltimos\b", re.IGNORECASE)
# Condições que só a consulta livre sabe atender: datas, dias da semana, formato das dezenas, vizinhos.
_CONDITION = re.compile(
    r"\b(?:segundas?|ter[çc]as?|quartas?|quintas?|sextas?|s[áa]bados?|domingos?|dias?|semanas?|m[êe]s|meses|anos?"
    r"|janeiro|fevereiro|mar[çc]o|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro"
    r"|pares|[íi]mpar(?:es)?|soma|sequ[êe]ncias?|primos|moldura|ganhador(?:es)?|desde|depois|entre|a partir)\b"
    r"|\b(?:em|de)\s+(?:19|20)\d{2}\b|\d/\d"
    r"|\b(?:concurso|sorteio|resultado)\s+(?:anterior|passado|seguinte)\b(?!\s+ao)",
    re.IGNORECASE,
)

_ALREADY = re.compile(
    r"\bj[áa]\s+(?:tinham?\s+|havia\s+|foi\s+|foram\s+)?(?:sa[íi]\w*|sortead\w*|repeti\w*|deu|rolou|aparec\w*|ocorr\w*)\b",
    re.IGNORECASE,
)
_HOW_MANY = re.compile(r"\bquantas\s+vezes\b|\bquantos\s+(?:concursos|sorteios)\b", re.IGNORECASE)
_CAME_OUT = re.compile(r"\b(?:saiu|sa[íi]ram|apareceu|apareceram|sortead\w+|repetiu|ocorreu)\b", re.IGNORECASE)
_NEW = re.compile(r"\bin[ée]dit\w*", re.IGNORECASE)
_REPEATED = re.compile(r"\brepeti[çc](?:[ãa]o|[õo]es)\b|\bdiagn[óo]stico\b", re.IGNORECASE)
_LAST_TIME = re.compile(r"\b[úu]ltima\s+(?:vez|ocorr[êe]ncia)\b", re.IGNORECASE)
_PROMISE = re.compile(r"\bgarant\w+|\bcerteza\b|\bvai\s+(?:sair|repetir|dar)\b|\bchances?\b", re.IGNORECASE)
_BASE = re.compile(
    r"\b(?:intervalo|base|recorte|per[íi]odo)\b.*\b(?:consultad|verifica|usad|conferid)\w*"
    r"|\bquantos\s+concursos\s+(?:voc[êe]\s+)?(?:consultou|conferiu|verificou)\b",
    re.IGNORECASE,
)
_PRIZE = re.compile(r"\bpr[êe]mios?\b|\breais\b|\bvalor(?:es)?\b|\b(?:teria\s+)?ganh(?:ou|aria|ado)\b", re.IGNORECASE)
_WON = re.compile(r"\bganh(?:ou|aria|ado)\b", re.IGNORECASE)
_LOWEST = re.compile(
    r"\bmenor\s+(?:aproxima\w+|acerto|n[úu]mero\s+de\s+acertos|pontua\w+)|\bm[íi]nimo\s+de\s+(?:acertos|pontos|dezenas)"
    r"|\bmenos\s+(?:acertou|acertos|pontos)|\bpior\b",
    re.IGNORECASE,
)
_HIGHEST = re.compile(
    r"\bmaior\s+(?:aproxima\w+|acerto|n[úu]mero\s+de\s+acertos|pontua\w+)|\bm[áa]ximo\s+de\s+(?:acertos|pontos|dezenas)"
    r"|\bmais\s+(?:perto|pr[óo]xim\w+|acertou|acertos|pontos)|\bmelhor\b",
    re.IGNORECASE,
)
_LIST = r"\d{1,2}(?:\s*(?:,|ou|e|a)\s*\d{1,2})*"
_HITS = re.compile(
    rf"\b({_LIST})(\s+ou\s+mais)?\s*(?:pontos?|acertos?|(?:dezenas|n[úu]meros)\s+iguais)\b"
    rf"|\b(?:fez|fizeram|bateu|bateram|deu|acertou|acertaram|pontuou)\s+(?:os\s+)?({_LIST})\b(?!\s*vez)(\s+ou\s+mais)?",
    re.IGNORECASE,
)
_HOW_MANY_HITS = re.compile(r"\bquant[oa]s\s+(?:acertos|pontos|dezenas|n[úu]meros)\b", re.IGNORECASE)
_AT_LEAST = re.compile(r"\b(?:pelo\s+menos|no\s+m[íi]nimo|m[íi]nimo\s+de)\s+(?=\d)", re.IGNORECASE)


@dataclass(frozen=True)
class GameQuestion:
    """aspect: geral, vezes, inedito, acertos, extremos, premio, garantia, base ou quantos (acertos em um concurso)."""

    aspect: str
    card: tuple[int, ...] = ()
    contest: int = 0  # Concurso de onde o jogo veio.
    latest: bool = False
    checked: int = 0  # Único concurso a conferir.
    until: int = 0
    last: int = 0
    hits: tuple[int, ...] = ()
    lowest: bool = False
    highest: bool = False
    counting: bool = False
    last_time: bool = False


def written_card(text: str) -> list[int]:
    """As dezenas de um jogo escrito ou colado na mensagem; vazio quando não há um."""
    for match in _WRITTEN_CARD.finditer(text):
        numbers = [int(token) for token in re.findall(r"\d+", match[0])]
        if len(set(numbers)) == len(numbers) and all(1 <= n <= TOTAL_NUMBERS for n in numbers):
            return sorted(numbers)
    return []


def has_condition(text: str) -> bool:
    return _CONDITION.search(text) is not None


def _number(match: re.Match[str] | None) -> int:
    return next((int(g) for g in match.groups() if g and g.isdigit()), 0) if match else 0


def _asked_hits(text: str) -> tuple[int, ...]:
    match = _HITS.search(text)
    if not match:
        return ()
    listed = match[1] or match[3]
    values = [int(n) for n in re.findall(r"\d+", listed)]
    if match[2] or match[4] or _AT_LEAST.search(text):
        values = list(range(min(values), DRAW_SIZE + 1))
    elif re.search(r"\d\s*a\s*\d", listed):
        values = list(range(min(values), max(values) + 1))
    return tuple(sorted({n for n in values if n <= DRAW_SIZE}, reverse=True))


def read_game_question(text: str, *, following: bool, asked: bool = False) -> GameQuestion | None:
    """A pergunta sobre um jogo, ou None quando a frase não é uma ou tem condição que não sei atender.

    following: a conversa já tem um jogo. asked: o Gemini já disse que é sobre um jogo inteiro.
    """
    card = tuple(written_card(text))
    pasted = _PASTED_CONTEST.search(text) if card else None
    if card:
        text = _WRITTEN_CARD.sub(" ", _PASTED_LINE.sub(" ", _PASTED_CONTEST.sub(" ", text)))
    plain = " ".join(text.split())
    if has_condition(plain):
        return None
    origin = _ORIGIN.search(plain)
    this = _THIS.search(plain)
    same_as_contest = False
    if this and re.match("mesm", this[0], re.IGNORECASE) and _ANY_CONTEST.search(plain):
        this = None  # Em "no concurso 3004 ... as mesmas dezenas", o jogo é o do concurso citado.
        same_as_contest = True
    pointed = bool(card or this or (following and _FOLLOW_UP.search(plain)))
    if not (pointed or origin or same_as_contest or asked):
        return None

    hits = _asked_hits(plain)
    lowest = _LOWEST.search(plain) is not None and not _AT_LEAST.search(plain)
    highest = _HIGHEST.search(plain) is not None
    counting = _HOW_MANY.search(plain) is not None
    already = _ALREADY.search(plain) is not None
    if _PROMISE.search(plain):
        aspect = "garantia"
    elif _BASE.search(plain):
        aspect = "base"
    elif _PRIZE.search(plain) and (hits or _WON.search(plain)):
        aspect = "premio"
    elif hits:
        aspect = "acertos"
    elif lowest or highest:
        aspect = "extremos"
    elif _HOW_MANY_HITS.search(plain) and _CHECKED.search(plain):
        aspect = "quantos"
    elif _NEW.search(plain):
        aspect = "inedito"
    elif counting and _CAME_OUT.search(plain):
        aspect = "vezes"
    elif asked or already or _REPEATED.search(plain):
        aspect = "geral"
    else:
        return None

    if not asked and not card and aspect in {"geral", "vezes"}:
        # "Quantas vezes essas dezenas saíram" pode ser uma a uma; e "essas dezenas 13 e 25" não é um jogo.
        numbers = (this and this["numbers"]) or (origin and origin["numbers"])
        if (numbers and not already) or re.search(r"(?<![\d/])(?!15\b)\d{1,2}(?![\d/])", _LAST_N.sub(" ", plain)):
            return None

    before, until = _number(_BEFORE.search(plain)), _number(_UNTIL.search(plain))
    contest = _number(origin) or _number(pasted)
    checked = _number(_CHECKED.search(plain))
    if not pointed and not contest:
        # Sem "esse jogo", o concurso citado é o do próprio jogo: "o que saiu no concurso 3003 já saiu antes?".
        contest, checked = (_number(_ANY_CONTEST.search(plain)) if not before and not until else 0), 0
    if aspect == "garantia":
        checked = 0
    if aspect == "quantos" and (not checked or checked == contest):
        return None  # Sem dois concursos diferentes, não há o que comparar.
    window = _LAST_N.search(plain)
    return GameQuestion(
        aspect=aspect,
        card=card,
        contest=contest,
        latest=not card and not contest and not this and _LATEST.search(plain) is not None,
        checked=0 if checked == contest else checked,
        until=before - 1 if before else until,
        last=_number(window),
        hits=hits,
        lowest=lowest,
        highest=highest,
        counting=counting,
        last_time=_LAST_TIME.search(plain) is not None,
    )


def join_numbers(numbers: Sequence[int]) -> str:
    return " ".join(f"{number:02d}" for number in sorted(numbers))


def times(count: int) -> str:
    return "1 vez" if count == 1 else f"{count} vezes"


def _contests(found: Sequence[int]) -> str:
    if len(found) == 1:
        return f"concurso {found[0]}"
    if len(found) > MAX_LISTED:
        return f"a primeira no concurso {found[0]} e a última no {found[-1]}"
    return f"concursos {', '.join(map(str, found[:-1]))} e {found[-1]}"


def answer_game_question(
    past: ContestHistory,
    cards: Sequence[tuple[int, ...]],
    question: GameQuestion,
    *,
    contest: int,
    prizes: PrizeRows = (),
) -> str:
    """contest: concurso de onde o jogo veio; ele não conta como repetição."""
    newest = past.draws[-1].contest
    if question.checked and past.position(question.checked) is None:
        raise ValueError(f"O concurso {question.checked} não está no banco. O último é o {newest}.")
    draws = [d for d in past.draws if not question.until or d.contest <= question.until]
    draws = draws[-question.last :] if question.last else draws
    if not draws:
        raise ValueError("Não há concursos no banco nesse intervalo.")
    period = (
        f"Todos os {len(draws)} concursos, até o {newest}"
        if len(draws) == len(past.draws)
        else f"Concursos {draws[0].contest} a {draws[-1].contest}"
    )
    drawn = next((d.numbers for d in past.draws if d.contest == question.checked), ())
    lines: list[str] = []
    for index, card in enumerate(cards, start=1):
        hits = {d.contest: len(set(card) & set(d.numbers)) for d in draws}
        every = {d.contest: len(set(card) & set(d.numbers)) for d in past.draws}
        # Sem o número do concurso, o jogo do último resultado é ele mesmo.
        own = contest if every.get(contest) == DRAW_SIZE else newest if every[newest] == DRAW_SIZE else 0
        answer = _answer(question, hits, card, drawn, own, prizes)
        label = f"Jogo do concurso {own}:" if own else "Jogo:"
        if len(cards) > 1:
            label = f"Jogo {index:02d}:"
        lines += [*([""] if lines else []), f"🔁 *{answer[0]}*", *answer[1:], "", label, join_numbers(card)]
        skipped = own in hits and question.aspect in {"acertos", "extremos", "premio"} and len(cards) == 1
        if skipped:
            period += f", sem contar o próprio {own}"
    return "\n".join([*lines, "", period] if not question.checked else lines)


def _answer(
    question: GameQuestion,
    hits: dict[int, int],
    card: Sequence[int],
    drawn: Sequence[int],
    own: int,
    prizes: PrizeRows,
) -> list[str]:
    others = {number: value for number, value in hits.items() if number != own}
    same = [number for number, value in others.items() if value == DRAW_SIZE]
    if question.checked:
        return _in_contest(question, card, drawn)
    if question.aspect == "garantia":
        return [
            "Não. Nenhum jogo tem garantia de sair.",
            f"Todo jogo de 15 dezenas tem a mesma chance em cada concurso: 1 em {comb(TOTAL_NUMBERS, DRAW_SIZE):,}.".replace(
                ",", "."
            ),
            "Até hoje, " + _came_out("vezes", same, own if own in hits else 0)[0].lower(),
        ]
    if question.aspect == "premio":
        return _prizes(question, others, prizes)
    if question.aspect == "acertos":
        return _hits(question, others)
    if question.aspect == "extremos":
        return [line for lowest in (False, True) if (question.lowest if lowest else question.highest)
                for line in _extreme(others, lowest=lowest)]
    lines = _came_out(question.aspect, same, own if own in hits else 0)
    if question.aspect in {"geral", "vezes"} and not same and others:
        best = max(others.values())
        close = [number for number, value in others.items() if value == best]
        lines.append(
            f"O mais perto foram {best} dezenas iguais, {times(len(close))}"
            f"{', a última' if len(close) > 1 else ','} no concurso {close[-1]}."
        )
    return lines


def _came_out(aspect: str, same: list[int], own: int) -> list[str]:
    """Quantas vezes o jogo saiu inteiro, com o começo que a pergunta pede."""
    if aspect == "vezes":
        total = len(same) + bool(own)
        if not total:
            return ["Nenhuma vez, esse jogo nunca saiu."]
        if not same:
            return [f"1 vez, só no próprio concurso {own}."]
        return [f"{times(total)[0].upper()}{times(total)[1:]}: {_contests(sorted([*same, own] if own else same))}."]
    if same:
        start = "Não é inédito, saiu" if aspect == "inedito" else "Sim, saiu"
        return [f"{start} {times(len(same))}: {_contests(same)}.", *([f"Além do próprio concurso {own}."] if own else [])]
    if aspect == "inedito":
        return [f"É inédito. Só saiu no próprio concurso {own}." if own else "É inédito, nunca saiu."]
    return [f"Não. Só saiu no próprio concurso {own}." if own else "Não, nunca saiu."]


def _in_contest(question: GameQuestion, card: Sequence[int], drawn: Sequence[int]) -> list[str]:
    value = len(set(card) & set(drawn))
    where = f"no concurso {question.checked}"
    if question.aspect == "acertos":
        return [f"{'Sim' if value in question.hits else 'Não'}. Fez {value} acertos {where}."]
    if question.aspect == "quantos":
        same = sorted(set(card) & set(drawn))
        return [f"{value} acertos {where}.", f"Dezenas iguais: {join_numbers(same)}"]
    if value == DRAW_SIZE:
        return [f"{'1 vez' if question.counting else 'Sim'}. Esse jogo saiu {where}."]
    return [f"{'Nenhuma' if question.counting else 'Não'}. Esse jogo não saiu {where}.", f"Lá ele fez {value} acertos."]


def _hits(question: GameQuestion, others: dict[int, int]) -> list[str]:
    lines = []
    for wanted in question.hits:
        found = [number for number, value in others.items() if value == wanted]
        if not found:
            lines.append(f"{wanted} acertos: nenhuma vez.")
        elif question.last_time:
            lines.append(f"A última vez com {wanted} acertos foi no concurso {found[-1]}. Ao todo, {times(len(found))}.")
        else:
            lines.append(f"{wanted} acertos: {times(len(found))}, {_contests(found)}.")
    any_found = any(value in question.hits for value in others.values())
    if not (question.counting or question.last_time):
        lines.insert(0, "Sim, já fez." if any_found else "Não, nunca fez.")
    if not any_found:
        lines += _extreme(others, lowest=False)
    return lines


def _extreme(others: dict[int, int], *, lowest: bool) -> list[str]:
    if not others:
        return ["Não há outro concurso para comparar."]
    value = min(others.values()) if lowest else max(others.values())
    found = [number for number, hits in others.items() if hits == value]
    return [f"{'Mínimo' if lowest else 'Máximo'}: {value} acertos, {times(len(found))}, {_contests(found)}."]


def _prizes(question: GameQuestion, others: dict[int, int], prizes: PrizeRows) -> list[str]:
    wanted = question.hits or tuple(range(DRAW_SIZE, 10, -1))
    found = {number: value for number, value in others.items() if value in wanted}
    named = " ou ".join(map(str, sorted(wanted))) if question.hits else "11 ou mais"
    if not found:
        return [f"Esse jogo nunca fez {named} acertos, então não há prêmio."]
    if max(wanted) < 11:
        return ["A Lotofácil só paga prêmio a partir de 11 acertos."]
    values = {(contest, hits): value for contest, hits, value, _ in prizes}
    known = {number: values[number, hits] for number, hits in found.items() if (number, hits) in values}
    recorded = sorted({row[0] for row in prizes})
    stored = (
        f"Só {len(recorded)} concursos têm prêmio gravado, entre o {recorded[0]} e o {recorded[-1]}."
        if recorded
        else "Nenhum concurso tem prêmio gravado."
    )
    if not known:
        return [
            "Não tenho o valor desses prêmios no banco.",
            f"Fez {named} acertos {times(len(found))}: {_contests(list(found))}.",
            stored,
        ]
    newest = list(known.items())[-MAX_LISTED:]
    return [
        f"{format_brl(sum(known.values()))} em {times(len(known))} com {named} acertos.",
        *([f"As {MAX_LISTED} mais recentes:"] if len(known) > MAX_LISTED else []),
        *(f"• Concurso {number}, {found[number]} acertos: {format_brl(value)}" for number, value in newest),
        *([f"Faltam {times(len(found) - len(known))} sem valor no banco. {stored}"] if len(found) > len(known) else []),
    ]
