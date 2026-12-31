"""Perguntas do dono sobre grupos de dezenas que mais saíram juntos, lidas aqui, sem o Gemini."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from math import comb

from lotoia.clients.game_questions import has_condition, join_numbers, times
from lotoia.models.draw import Draw
from lotoia.statistics.contest_queries import ContestHistory
from lotoia.statistics.draws_sandbox import WEEKDAYS, date_parts
from lotoia.statistics.number_groups import rank_groups
from lotoia.statistics.official_pattern_memory import DRAW_SIZE, TOTAL_NUMBERS

MAX_GROUPS = 10
MAX_CONTESTS = 8

_NAMES = {2: "duplas", 3: "trios", 4: "quadras", 5: "quinas"}
_WORDS = ("duas", "três", "quatro", "cinco", "seis", "sete", "oito", "nove", "dez", "onze", "doze", "treze", "quatorze", "quinze")
_SIZES = {word: size for size, word in enumerate(_WORDS, start=2)} | {"tres": 3, "catorze": 14}
_N = rf"(\d{{1,2}}|{'|'.join(sorted(_SIZES, key=len, reverse=True))})"
_NUMBERS = r"(?:dezenas|n[úu]meros)"
# "Na Quina" e "Dupla Sena" são outras loterias.
_NAMED = re.compile(r"(?<!\bna )(?<!\bda )\b(?:(\d{1,2})\s+)?(?:(duplas?(?!\s+sena)|par(?:es)? de dezenas)|(trios?)|(quadras?)|(quinas?))\b", re.IGNORECASE)
_SIZED = re.compile(
    rf"\b(?:(\d{{1,2}})\s+)?(?:grupos?|conjuntos?|combina[çc]\w+)\s+(?:de|com)\s+{_N}(?:\s+{_NUMBERS})?\b"
    rf"|\bmesm[ao]s\s+{_N}\s+{_NUMBERS}\b"
    rf"|\b{_N}\s+{_NUMBERS}\s+(?:iguais|juntas|juntos|repetidas|repetidos)\b"
    rf"|\b{_N}\s+{_NUMBERS}(?=.*\b(?:juntas|juntos)\b)",
    re.IGNORECASE,
)
_MOST = re.compile(r"\b(?:mais|maior(?:es)?)\b|\brepet\w+", re.IGNORECASE)
_LAST_N = re.compile(r"\b[úu]ltimos\s+(\d{1,4})(?:\s+(?:concursos|sorteios))?\b|\b(\d{1,4})\s+[úu]ltimos(?:\s+(?:concursos|sorteios))?\b", re.IGNORECASE)
_RANGE = re.compile(r"\b(?:do|entre\s+o|entre\s+os\s+concursos)\s+(?:concurso\s+)?(\d{1,5})\s+(?:ao|at[ée]\s+o|e\s+o|e)\s+(?:concurso\s+)?(\d{1,5})\b", re.IGNORECASE)
_YEAR = re.compile(r"\b(?:(?:em|de|do|no|ano)\s+)*((?:19|20)\d{2})\b", re.IGNORECASE)
_WEEKDAY = re.compile(r"\b(?:[aàn]?[ao]?s?\s+)?(segunda|ter[çc]a|quarta|quinta|sexta|s[áa]bado|domingo)s?(?:[- ]feiras?)?\b", re.IGNORECASE)
_UNSUPPORTED = re.compile(
    r"\d|\b(?:menos|nunca|n[ãa]o|com|sem|contendo|incluindo|exceto|atrasad\w+|pr[êe]mios?|previs\w+|pr[óo]xim\w+|seguid\w+"
    r"|consecutiv\w+|mega\w*|lotomania|turbo|jogos?|cart\w+|fa[çc]a|gere|gerar|monte)\b",
    re.IGNORECASE,
)
# "Qual jogo já se repetiu?" é sobre os 15 números de qualquer concurso, não sobre um jogo da conversa.
_GAMES = r"(?:qua(?:l|is)|quantos|que|algum|alguns|h[áa]|houve|teve|existe\w*|tem)\s+(?:algum\s+)?(?:jogos?|resultados?)(?:\s+(?:de|com)\s+15(?:\s+dezenas)?)?"
_REPEATED_GAME = re.compile(
    rf"\b{_GAMES}\s+(?:(?:que|j[áa]|mais|se)\s+)*(?:repet\w+|sa(?:iu|[íi]ram)\s+(?:mais\s+de\s+uma\s+vez|(?:duas|2)\s+vezes))",
    re.IGNORECASE,
)
_NEVER_DRAWN = re.compile(
    rf"\b{_GAMES}\s+(?:(?:que|ainda|nunca|n[ãa]o|jamais|foi|foram)\s+)*(?:nunca|n[ãa]o|jamais)\s+(?:foi\s+|foram\s+)?(?:sa[ií]\w*|sortead\w+)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class GroupQuestion:
    size: int
    quantity: int = 0
    last: int = 0
    first_contest: int = 0
    last_contest: int = 0
    year: int = 0
    weekday: str = ""


def _size(text: str) -> int:
    return int(text) if text.isdigit() else _SIZES[text.lower()]


def read_group_question(text: str, *, size: int = 0) -> GroupQuestion | None:
    """A pergunta sobre grupos, ou None quando não é uma ou tem condição que não sei atender.

    size: tamanho que o Gemini entendeu, para frases que só ele reconheceu.
    """
    plain = " ".join(text.split())
    repeated = _REPEATED_GAME.search(plain)
    if repeated:
        plain, size = _REPEATED_GAME.sub(" ", plain, count=1), DRAW_SIZE
    named, sized = _NAMED.search(plain), _SIZED.search(plain)
    if repeated and (named or sized):
        return None
    quantity = 0
    if sized:
        size = _size(next(group for group in sized.groups()[1:] if group))
        quantity = int(sized[1] or 0)
    elif named:
        size = next(index for index in range(2, 6) if named[index])
        quantity = int(named[1] or 0)
    elif not size:
        return None
    if (sized or named) and not _MOST.search(plain):
        return None
    rest = (_SIZED if sized else _NAMED).sub(" ", plain, count=1) if sized or named else plain
    question = GroupQuestion(size=size, quantity=quantity)
    if match := _RANGE.search(rest):
        low, high = sorted((int(match[1]), int(match[2])))
        question = replace(question, first_contest=low, last_contest=high)
        rest = _RANGE.sub(" ", rest, count=1)
    if match := _LAST_N.search(rest):
        question = replace(question, last=int(match[1] or match[2]))
        rest = _LAST_N.sub(" ", rest, count=1)
    if match := _YEAR.search(rest):
        question = replace(question, year=int(match[1]))
        rest = _YEAR.sub(" ", rest, count=1)
    if match := _WEEKDAY.search(rest):
        found = match[1].lower().replace("terca", "terça").replace("sabado", "sábado")
        question = replace(question, weekday=found)
        rest = _WEEKDAY.sub(" ", rest, count=1)
    if not (sized or named or repeated):
        rest = re.sub(rf"\b{_N}\b", " ", rest, count=1, flags=re.IGNORECASE)  # O tamanho, como em "e de 14?".
    return None if _UNSUPPORTED.search(rest) or has_condition(rest) else question


def asks_never_drawn(text: str) -> bool:
    """"Qual jogo de 15 dezenas ainda não saiu?", sem mais nenhuma condição."""
    plain = " ".join(text.split())
    rest = _NEVER_DRAWN.sub(" ", plain, count=1)
    return rest != plain and not _UNSUPPORTED.search(rest) and not has_condition(rest)


def answer_never_drawn(past: ContestHistory) -> str:
    total = comb(TOTAL_NUMBERS, DRAW_SIZE)
    drawn = len({tuple(sorted(draw.numbers)) for draw in past.draws})
    return "\n".join(
        [
            "🔎 *Jogos de 15 dezenas que ainda não saíram*",
            f"Todos os {len(past.draws)} concursos, até o {past.draws[-1].contest}",
            "",
            f"Faltam *{_thousands(total - drawn)}* dos {_thousands(total)} jogos possíveis. Já saíram {_thousands(drawn)}.",
            "São muitos para listar. Para conferir um, mande: \"esse jogo já saiu?\" com as 15 dezenas.",
            "Todos têm a mesma chance em cada concurso, tenham saído ou não.",
        ]
    )


def _thousands(value: int) -> str:
    return f"{value:,}".replace(",", ".")


def has_period(question: GroupQuestion) -> bool:
    return bool(question.last or question.first_contest or question.year or question.weekday)


def _chosen_draws(past: ContestHistory, question: GroupQuestion) -> tuple[list[Draw], str]:
    draws = list(past.draws)
    words = []
    if question.first_contest:
        draws = [d for d in draws if question.first_contest <= d.contest <= question.last_contest]
    if question.year or question.weekday:
        dated = [(d, date_parts(d.date)) for d in draws]
        draws = [
            d
            for d, (_, year, _, _, weekday) in dated
            if (not question.year or year == question.year) and (not question.weekday or weekday == question.weekday)
        ]
        if question.weekday:
            words.append(("aos " if question.weekday in WEEKDAYS[5:] else "às ") + question.weekday + "s")
        if question.year:
            words.append(f"em {question.year}")
    if question.last:
        draws = draws[-question.last :]
    if not draws:
        raise ValueError("Não há concursos no banco nesse período.")
    if len(draws) == len(past.draws):
        return draws, f"Todos os {len(draws)} concursos, até o {draws[-1].contest}"
    count = "1 concurso" if len(draws) == 1 else f"{len(draws)} concursos"
    return draws, f"{' '.join([count, *words])}, do {draws[0].contest} ao {draws[-1].contest}"


def _where(contests: Sequence[int]) -> str:
    if len(contests) > MAX_CONTESTS:
        return f"a primeira no {contests[0]} e a última no {contests[-1]}"
    if len(contests) == 1:
        return f"concurso {contests[0]}"
    return f"concursos {', '.join(map(str, contests[:-1]))} e {contests[-1]}"


def answer_group_question(past: ContestHistory, question: GroupQuestion) -> str:
    draws, period = _chosen_draws(past, question)
    asked = question.quantity or MAX_GROUPS
    ranking = rank_groups(draws, question.size, min(asked, MAX_GROUPS))
    name = _NAMES.get(question.size, f"grupos de {question.size} dezenas")
    title = f"🔗 *{name[0].upper()}{name[1:]} que mais saíram*"
    if question.size == 15:
        title = "🔗 *Jogos de 15 dezenas que mais saíram*"
    if ranking.best <= 1:
        one = {2: "Nenhuma dupla", 3: "Nenhum trio", 4: "Nenhuma quadra", 5: "Nenhuma quina", 15: "Nenhum jogo de 15 dezenas"}
        return f"{title}\n{period}\n\n{one.get(question.size, f'Nenhum grupo de {question.size} dezenas')} saiu mais de uma vez."
    # Sem uma quantidade no pedido, vão só os empatados em primeiro.
    groups = [g for g in ranking.groups if question.quantity or len(g.contests) == ranking.best]
    tie = f"O máximo foi {times(ranking.best)}"
    if ranking.tied > 1:
        tie += f", com {ranking.tied} empatad{'a' if question.size in {2, 4, 5} else 'o'}s"
    lines = [title, period, "", f"{tie}."]
    if ranking.tied > len(groups):
        lines.append(f"Mostro {len(groups)}.")
    if question.quantity > MAX_GROUPS:
        lines.append(f"Por aqui mostro até {MAX_GROUPS} por vez.")
    for group in groups:
        lines += ["", f"*{join_numbers(group.numbers)}*", f"{times(len(group.contests))}: {_where(group.contests)}"]
    return "\n".join(lines)
