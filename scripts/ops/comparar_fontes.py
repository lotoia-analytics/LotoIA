"""Mede a que horas cada fonte publica o resultado da Lotofácil. Só lê; não grava nada.

Antes das 20h30 de Brasília confere uma vez se a API Loterias responde e bate com o banco.
Depois disso, consulta as fontes a cada minuto até todas terem o concurso novo completo.
"""

from __future__ import annotations

import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import psycopg2

BRT = ZoneInfo("America/Sao_Paulo")
API = os.environ.get("API_LOTERIAS_URL", "https://apiloterias.com.br/app/v2/resultado")
MIRROR = "https://loteriascaixa-api.herokuapp.com/api/lotofacil"
MAX_MONITOR = timedelta(hours=4)


def _log(text: str) -> None:
    print(datetime.now(BRT).strftime("%H:%M:%S"), text, flush=True)


def _get(url: str) -> dict[str, Any]:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=20) as response:
        data = json.load(response)
    return data if isinstance(data, dict) else {}


def _api(contest: int, *, early: bool = False) -> dict[str, Any]:
    params = {"loteria": "lotofacil", "token": os.environ["APILOTERIAS_TOKEN"], "concurso": contest}
    if early:
        params["antecipado"] = "true"
    return _get(f"{API}?{urllib.parse.urlencode(params)}")


def _numbers(values: object) -> list[int]:
    return sorted(int(v) for v in values) if isinstance(values, list) else []


def _state(contest: int, number: object, numbers: list[int], prizes: list[Any]) -> str:
    """vazio, parcial, dezenas ou completo (dezenas e prêmios)."""
    if str(number) != str(contest) or not numbers:
        return "vazio"
    if len(set(numbers)) != 15:
        return "parcial"
    return "completo" if any(float(p or 0) > 0 for p in prizes) else "dezenas"


def _from_api(contest: int, early: bool) -> tuple[str, list[int]]:
    data = _api(contest, early=early)
    numbers = _numbers(data.get("dezenas"))
    prizes = [row.get("valor_premio") for row in data.get("premiacao") or []]
    return _state(contest, data.get("numero_concurso"), numbers, prizes), numbers


def _from_mirror(contest: int) -> tuple[str, list[int]]:
    data = _get(f"{MIRROR}/{contest}")
    numbers = _numbers(data.get("dezenas"))
    prizes = [row.get("valorPremio") for row in data.get("premiacoes") or []]
    return _state(contest, data.get("concurso"), numbers, prizes), numbers


def _database(contest: int | None = None) -> tuple[int, str, list[int], bool] | None:
    """Concurso, estado, dezenas e se veio da Caixa pelo computador."""
    connection = psycopg2.connect(os.environ["DATABASE_URL"], connect_timeout=15)
    try:
        connection.set_session(readonly=True)
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT contest_number, dezenas, metadata_json FROM imported_contests "
                "WHERE contest_number = COALESCE(%s, contest_number) ORDER BY contest_number DESC LIMIT 1",
                (contest,),
            )
            row = cursor.fetchone()
    finally:
        connection.close()
    if row is None:
        return None
    metadata = json.loads(row[2] or "{}")
    numbers = sorted(int(n) for n in row[1].split(","))
    prizes = [tier.get("valorPremio") for tier in metadata.get("listaRateioPremio") or []]
    return row[0], _state(row[0], row[0], numbers, prizes), numbers, "nomeMunicipioUFSorteio" in metadata


def _from_database(contest: int) -> tuple[str, list[int]]:
    row = _database(contest)
    if row is None:
        return "vazio", []
    return row[1] + (" (Caixa, pelo computador)" if row[3] else " (outra fonte)"), row[2]


def check_once(contest: int, expected: list[int]) -> int:
    state, numbers = _from_api(contest, early=False)
    same = numbers == expected
    _log(f"API Loterias, concurso {contest}: {state}; dezenas iguais às do banco: {'sim' if same else 'não'}")
    return 0 if same and state == "completo" else 1


def monitor(contest: int) -> int:
    sources = {
        "API Loterias (antecipado)": lambda: _from_api(contest, True),
        "API Loterias": lambda: _from_api(contest, False),
        "Espelho atual": lambda: _from_mirror(contest),
        "LotoIA": lambda: _from_database(contest),
    }
    last: dict[str, tuple[str, list[int]]] = {}
    errors: dict[str, str] = {}
    end = datetime.now(BRT) + MAX_MONITOR
    _log(f"Esperando o concurso {contest}")
    while datetime.now(BRT) < end:
        for name, read in sources.items():
            if last.get(name, ("",))[0].startswith("completo"):
                continue
            try:
                current = read()
            except Exception as exc:  # noqa: BLE001 - uma fonte fora do ar não pode parar a medição
                # Só o tipo e o código: o texto do erro pode trazer o endereço com o token.
                problem = f"{type(exc).__name__} {getattr(exc, 'code', '')}".strip()
                if errors.get(name) != problem:
                    errors[name] = problem
                    _log(f"{name}: erro {problem}")
                continue
            errors.pop(name, None)
            if last.get(name) != current:
                last[name] = current
                _log(f"{name}: {current[0]} {' '.join(f'{n:02d}' for n in current[1])}")
        if len(last) == len(sources) and all(state.startswith("completo") for state, _ in last.values()):
            break
        time.sleep(60)
    finals = {tuple(numbers) for state, numbers in last.values() if len(numbers) == 15}
    _log("Fim. " + ("As dezenas são iguais em todas as fontes." if len(finals) == 1 else f"Dezenas diferentes: {finals}"))
    return 0


def main() -> int:
    if not os.environ.get("APILOTERIAS_TOKEN", "").strip():
        _log("Falta o segredo APILOTERIAS_TOKEN no GitHub.")
        return 0
    latest = _database()
    if latest is None:
        return 1
    now = datetime.now(BRT)
    if (now.hour, now.minute) < (20, 30):
        return check_once(latest[0], latest[2])
    return monitor(latest[0] + 1)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001 - o registro é público: sem texto nem endereço do erro
        _log(f"Erro {type(exc).__name__} {getattr(exc, 'code', '')}")
        raise SystemExit(1) from None
