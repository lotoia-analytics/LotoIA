"""Perguntas do dono sobre um valor certo de um padrão, como "quantos concursos tiveram 11 pares?", sem o Gemini."""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np

from lotoia.clients.game_questions import has_condition, times
from lotoia.statistics.contest_queries import ContestHistory
from lotoia.statistics.official_pattern_memory import DRAW_SIZE, REPEAT

MAX_LISTED = 12

_VALUE = re.compile(
    r"\b(\d{1,2})\s+(?:(?:dezenas|n[úu]meros)\s+)?(?:(pares(?!\s+de\b))|([íi]mpares)|(primos)|((?:de\s+)?fibonacci)"
    r"|([nd]a\s+moldura)|(repetid[ao]s\s+do\s+(?:concurso|sorteio)\s+anterior))(?!\w)",
    re.IGNORECASE,
)
_KEYS = (
    ("pares", "dezenas pares"),
    ("impares", "dezenas ímpares"),
    ("primos", "números primos"),
    ("fibonacci", "números de Fibonacci"),
    ("moldura", "dezenas na moldura"),
    (REPEAT, "dezenas repetidas do concurso anterior"),
)
_COUNTING = re.compile(r"\bquant[oa]s\s+(?:concursos|sorteios|vezes|jogos|resultados)\b", re.IGNORECASE)
_LAST_N = re.compile(r"\b(?:n[oa]s\s+)?[úu]ltimos\s+(\d{1,4})(?:\s+(?:concursos|sorteios))?\b", re.IGNORECASE)
# Outro número, uma comparação ou outra condição ficam com a consulta livre.
_UNSUPPORTED = re.compile(
    r"\d|\b(?:mais|menos|m[íi]nimo|m[áa]ximo|at[ée]|ou|e|n[ãa]o|sem|com\s+a|seguid\w+|consecutiv\w+|pr[êe]mios?|acumul\w+"
    r"|mega\w*|turbo|esse|essa)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class PatternQuestion:
    key: str
    label: str
    value: int
    last: int = 0


def names_a_value(text: str) -> bool:
    """Se a frase fala de um valor certo do padrão; a tabela dos mais comuns não a responde."""
    return _VALUE.search(" ".join(text.split())) is not None


def read_pattern_question(text: str) -> PatternQuestion | None:
    plain = " ".join(text.split())
    match = _VALUE.search(plain)
    if not match or not _COUNTING.search(plain):
        return None
    rest = _VALUE.sub(" ", plain, count=1)
    window = _LAST_N.search(rest)
    rest = _LAST_N.sub(" ", rest, count=1)
    if _UNSUPPORTED.search(rest) or has_condition(rest):
        return None
    key, label = next(pair for pair, found in zip(_KEYS, match.groups()[1:], strict=True) if found)
    return PatternQuestion(key=key, label=label, value=int(match[1]), last=int(window[1]) if window else 0)


def answer_pattern_question(past: ContestHistory, question: PatternQuestion) -> str:
    window = min(question.last or len(past.draws), len(past.draws))
    odd = question.key == "impares"
    values = past.features["pares" if odd else question.key][-window:]
    wanted = DRAW_SIZE - question.value if odd else question.value
    contests = [int(n) for n in past.contests[-window:][np.asarray(values) == wanted]]
    last = past.draws[-1].contest
    period = (
        f"Todos os {window} concursos, até o {last}"
        if window == len(past.draws)
        else f"Últimos {window} concursos ({past.draws[-window].contest} a {last})"
    )
    title = f"📐 *Concursos com {question.value} {question.label}*"
    if not contests:
        return f"{title}\n{period}\n\nNenhuma vez."
    share = f"{len(contests) / window * 100:.1f}%".replace(".", ",")
    if len(contests) == 1:
        where = f"No concurso {contests[0]}."
    elif len(contests) <= MAX_LISTED:
        where = f"Concursos {', '.join(map(str, contests[:-1]))} e {contests[-1]}."
    else:
        where = f"A última no concurso {contests[-1]}."
    return f"{title}\n{period}\n\n*{times(len(contests))}* ({share})\n{where}"
