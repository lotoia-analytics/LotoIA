"""API Loterias (apiloterias.com.br), fonte paga usada quando a Caixa recusa o servidor.

As dezenas saem nela antes da confirmação da Caixa. Aqui só passa o resultado completo, com os
prêmios, que ela publica depois da Caixa. O token vai no endereço, então nenhum erro o repete.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import requests

API_LOTERIAS_URL = "https://apiloterias.com.br/app/v2/resultado"
SAO_PAULO = ZoneInfo("America/Sao_Paulo")
# Com o token errado ou vencido, a API pode devolver concursos antigos ao acaso.
LATEST_MAX_AGE = timedelta(days=7)


def fetch_api_loterias(
    token: str,
    contest_number: int | None = None,
    *,
    session: requests.Session | None = None,
    timeout_seconds: float = 15.0,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Resultado completo, no formato da Caixa. Levanta RuntimeError se ainda não estiver completo."""
    params: dict[str, str] = {"loteria": "lotofacil", "token": token}
    if contest_number is not None:
        params["concurso"] = str(contest_number)
    try:
        response = (session or requests.Session()).get(API_LOTERIAS_URL, params=params, timeout=timeout_seconds)
        status = int(response.status_code)
        data = response.json() if status == 200 else None
    except (requests.RequestException, ValueError) as exc:
        raise RuntimeError(f"API Loterias falhou: {type(exc).__name__}") from None
    if not isinstance(data, dict):
        raise RuntimeError(f"API Loterias respondeu {status} sem resultado.")

    tiers = [
        {
            "descricaoFaixa": row.get("quantidade_acertos"),
            "faixa": row.get("faixa"),
            "numeroDeGanhadores": row.get("numero_ganhadores"),
            "valorPremio": row.get("valor_premio"),
        }
        for row in data.get("premiacao") or []
    ]
    if data.get("rateio_processamento") or not any(float(tier["valorPremio"] or 0) > 0 for tier in tiers):
        raise RuntimeError("API Loterias ainda não tem o resultado completo.")

    if contest_number is None:
        today = (now or datetime.now(SAO_PAULO)).astimezone(SAO_PAULO).date()
        try:
            drawn_on = datetime.strptime(str(data.get("data_concurso")), "%d/%m/%Y").date()
        except ValueError:
            raise RuntimeError("API Loterias não informou a data do sorteio.") from None
        if not timedelta(0) <= today - drawn_on <= LATEST_MAX_AGE:
            raise RuntimeError("API Loterias devolveu um concurso antigo.")
    elif str(data.get("numero_concurso")) != str(contest_number):
        raise RuntimeError("API Loterias devolveu outro concurso.")

    return {
        "numero": data.get("numero_concurso"),
        "dataApuracao": data.get("data_concurso"),
        "listaDezenas": data.get("dezenas"),
        "listaRateioPremio": tiers,
        "source": "apiloterias",
    }
