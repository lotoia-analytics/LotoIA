"""Usa o Gemini para entender a pergunta do dono e, fora das consultas prontas, montar o SQL dela.

Quem calcula é sempre a LotoIA, e o Gemini nunca recebe os resultados nem acessa o banco (ADR 058).

Vai para o Google apenas o texto que o dono escreveu, sem telefone e sem números longos
(CPF, celular). No plano grátis o Google pode usar esse texto para melhorar os produtos dele.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from typing import Any

import requests

from lotoia.statistics.contest_queries import QUERY_LABELS
from lotoia.statistics.draws_sandbox import SCHEMA as TABLES

logger = logging.getLogger(__name__)

API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
MAX_TEXT = 500

QUERIES = (
    "frequencia",
    "atraso",
    "dezenas",
    "gerar_jogos",
    "resultado",
    "ciclo",
    "padrao",
    "analisar_cartao",
    "ja_saiu",
    "grupos",
    "proximo_concurso",
    "livre",
    "ajuda",
)
NOT_SAID = "nao_informada"
BASES = ("mais_saem", "menos_saem", "mais_atrasadas", "padrao_lotoia")

_NUMBERS = {"type": "array", "items": {"type": "integer"}}
SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "consulta": {"type": "string", "enum": list(QUERIES)},
        "ordem": {"type": "string", "enum": ["mais", "menos", NOT_SAID]},
        "concursos": {"type": "integer"},
        "quantidade": {"type": "integer"},
        "base": {"type": "string", "enum": [*BASES, NOT_SAID]},
        "dezenas": _NUMBERS,
        "excluir": _NUMBERS,
        "tamanho": {"type": "integer"},
        "concurso": {"type": "integer"},
        "padrao": {"type": "string", "enum": list(QUERY_LABELS)},
    },
    # Obrigatórios para uma omissão do Gemini não virar, calada, um valor padrão.
    "required": ["consulta", "ordem", "base", "concursos", "quantidade"],
}

INSTRUCTION = f"""Você classifica perguntas sobre a Lotofácil da Caixa (dezenas de 1 a 25, 15 sorteadas).
Responda só com o JSON. Nunca calcule nem invente resultados. Não suponha o que a pessoa não disse.

consulta:
- frequencia: ranking das dezenas que mais ou menos saíram.
- atraso: dezenas há mais concursos sem sair.
- dezenas: quantas vezes saíram dezenas específicas; coloque-as em "dezenas".
- gerar_jogos: montar jogos ou cartões.
- resultado: dezenas sorteadas em um concurso.
- ciclo: ciclo das dezenas, quais faltam para fechar.
- padrao: com que frequência sai cada valor de um padrão; escolha em "padrao".
- analisar_cartao: avaliar um cartão de 15 dezenas ou mais que a pessoa mandou.
- ja_saiu: se um jogo inteiro, ou as 15 dezenas de um concurso, já tinha sido sorteado igual antes, ou
  quantas vezes; vale também para "esse jogo" e "essas dezenas", ditos da resposta anterior do bot.
- grupos: quais grupos de N dezenas (duplas, trios, "13 dezenas iguais") mais saíram juntos ou se repetiram;
  ponha N em "tamanho" e quantos grupos listar em "quantidade". Se o grupo tiver de conter uma dezena, use livre.
- proximo_concurso: número, dia ou hora do próximo sorteio.
- livre: qualquer outra pergunta sobre os resultados da Lotofácil, inclusive quando houver condição que os
  campos abaixo não cobrem: mês, ano, dia da semana, data, faixa de concursos, sequências, comparações, prêmios e ganhadores. Na dúvida entre ela e as de cima, use livre.
- ajuda: só conversa, outra loteria (Mega-Sena, Lotofácil Turbo) ou assunto sem relação com a Lotofácil.

Campos:
- ordem, em frequencia: "mais" ou "menos"; nas outras consultas, "{NOT_SAID}".
- concursos: quantos concursos recentes olhar; 0 se a pessoa não disse.
- quantidade: quantas dezenas listar ou quantos jogos montar; 0 se a pessoa não disse.
- base, em gerar_jogos: "mais_saem" (mais saem, mais sorteadas, quentes), "menos_saem" (menos saem, frias),
  "mais_atrasadas", ou "padrao_lotoia" só se a pessoa pedir o padrão da LotoIA. Se ela não disser no que
  se basear, e nas outras consultas, "{NOT_SAID}".
- dezenas: em gerar_jogos, as dezenas fixas. excluir: as que não podem entrar.
- tamanho: dezenas por jogo ou, em grupos, por grupo, se a pessoa disse.
- concurso: número do concurso em resultado ou ja_saiu. Omita para o último ou se a pessoa não disse.
- padrao: {"; ".join(f"{key} = {label}" for key, label in QUERY_LABELS.items())}.

Se vier uma pergunta anterior, a atual é continuação dela ("e nos últimos 50?"): complete o que falta e troque o que mudou.

Exemplo: "faça um jogo de 15 dezenas baseado nos números que mais saem" é gerar_jogos com base mais_saem,
quantidade 1, tamanho 15, concursos 0 e ordem {NOT_SAID}."""


class GeminiError(RuntimeError):
    """O Gemini não respondeu; a mensagem vai para o dono."""


NO_KEY_MESSAGE = (
    "As consultas ainda não estão ligadas: falta a chave GEMINI_API_KEY no serviço "
    "intuitive-gratitude do Railway."
)
LIMIT_MESSAGE = "O limite grátis do Gemini acabou por agora. Tente de novo em alguns minutos; se continuar, amanhã."
KEY_REFUSED_MESSAGE = "O Gemini recusou o pedido. Confira a chave GEMINI_API_KEY no Railway."
UNAVAILABLE_MESSAGE = "Não consegui falar com o Gemini agora. Tente de novo em instantes."

_LONG_NUMBER = re.compile(r"\+?\d{6,}|\d{3}\.\d{3}\.\d{3}[-\s]?\d{2}|\(?\d{2}\)?\s?9?\d{4}[-\s]\d{4}\b")


def safe_text(text: str) -> str:
    """Tira CPF, celular e outros números longos antes de o texto sair daqui."""
    return _LONG_NUMBER.sub("#", " ".join(str(text or "").split()))[:MAX_TEXT]


def _ask(instruction: str, prompt: str, schema: dict[str, Any], session: Any) -> dict[str, Any]:
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        raise GeminiError(NO_KEY_MESSAGE)
    body = {
        "systemInstruction": {"parts": [{"text": instruction}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseJsonSchema": schema,
        },
    }
    url = API_URL.format(model=os.getenv("GEMINI_MODEL", "").strip() or DEFAULT_MODEL)
    for attempt in range(2):
        try:
            response = session.post(url, json=body, headers={"x-goog-api-key": key}, timeout=15)
        except requests.RequestException as exc:
            logger.warning("GEMINI_UNREACHABLE error=%s", type(exc).__name__)
            raise GeminiError(UNAVAILABLE_MESSAGE) from exc
        if response.status_code < 500 or attempt:
            break
        time.sleep(1)
    if response.status_code != 200:
        logger.warning("GEMINI_REFUSED status=%s body=%s", response.status_code, response.text[:300])
        if response.status_code == 429:
            raise GeminiError(LIMIT_MESSAGE)
        raise GeminiError(KEY_REFUSED_MESSAGE if response.status_code < 500 else UNAVAILABLE_MESSAGE)
    try:
        parts = response.json()["candidates"][0]["content"]["parts"]
        found = json.loads("".join(part.get("text", "") for part in parts if not part.get("thought")))
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        logger.warning("GEMINI_BAD_ANSWER error=%s", type(exc).__name__)
        raise GeminiError(UNAVAILABLE_MESSAGE) from exc
    return found if isinstance(found, dict) else {}


def _with_previous(text: str, previous: str) -> str:
    prompt = f"Pergunta: {safe_text(text)}"
    return f"Pergunta anterior: {safe_text(previous)}\n{prompt}" if previous else prompt


def read_question(text: str, *, previous: str = "", session: Any = requests) -> dict[str, Any]:
    """Devolve o pedido em campos. Os valores ainda precisam ser conferidos por quem usa."""
    return _ask(INSTRUCTION, _with_previous(text, previous), SCHEMA, session)


SQL_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "sql": {"type": "string"},
        "titulo": {"type": "string"},
        "calculo": {"type": "string"},
    },
    "required": ["sql", "titulo", "calculo"],
}

GAP_EXAMPLE = """WITH fora AS (SELECT concurso, concurso - row_number() OVER (ORDER BY concurso) AS trecho
    FROM concursos WHERE concurso NOT IN (SELECT concurso FROM sorteadas WHERE dezena = 13)),
  trechos AS (SELECT count(*) AS concursos_seguidos, min(concurso) AS do_concurso, max(concurso) AS ao_concurso
    FROM fora GROUP BY trecho)
  SELECT * FROM trechos WHERE concursos_seguidos = (SELECT max(concursos_seguidos) FROM trechos)
  ORDER BY do_concurso DESC LIMIT 15"""

SQL_INSTRUCTION = f"""Você escreve UMA consulta SQLite (SELECT ou WITH, sem RECURSIVE) que responde a uma pergunta
sobre a Lotofácil da Caixa. Outra pessoa executa a consulta; você não vê os dados. Nunca escreva resultados.

Tabelas:
{TABLES}
Significado:
- concursos: um por linha. data em AAAA-MM-DD; dia_semana é segunda, terça, quarta, quinta, sexta, sábado ou
  domingo; jogo são as 15 dezenas em ordem, "01 02 03 ..."; pares, impares, primos, fibonacci e moldura contam
  as dezenas de cada tipo; repetidas conta as que vieram do concurso anterior. ganhadores_15 é quantos fizeram
  15 pontos; acumulou é 1 quando ninguém fez. Acumulou, sem ganhador e "ninguém fez 15" são a mesma coisa.
- sorteadas: uma linha por dezena sorteada; posicao é a ordem crescente, de 1 a 15. É a tabela certa para
  frequência, duplas e trios (junte-a com ela mesma com a.dezena < b.dezena).
- dezenas: as 25 dezenas do volante; par, primo, fibonacci e moldura são 0 ou 1.
- premios: por concurso e acertos (11 a 15). Concurso sem prêmio gravado não aparece nela.
  Quando ninguém acertou, a linha existe, com ganhadores 0 e valor NULL: nunca procure linha que falta.

Regras:
- "Último" é o maior concurso. "Últimos N" são os N maiores.
- Inclua a contagem que sustenta a resposta e, em porcentagens, o total usado.
- Ordene do mais importante para o menos e use LIMIT 15 ou menos.
- Dê às colunas nomes curtos em português, sem acento: "vezes", "concurso", "dezena". Use "dezena" ou
  "dezena_1", "dezena_2" para dezenas, "percentual" para porcentagem de 0 a 100 e "valor" para reais.
- Sem período na pergunta, use todos os concursos. Se vier uma pergunta anterior, a atual é
  continuação dela: complete o que falta, inclusive o período, e troque o que mudou.
- Em calculo, diga sempre o período usado.
- "vezes" é só para quantas vezes algo aconteceu. Concursos em sequência vão em "concursos_seguidos".
- Intervalo ou sequência: mostre também o primeiro e o último concurso, em "do_concurso" e "ao_concurso", e todos os
  empatados. Conte também o trecho ainda aberto. Modelo, para o maior intervalo sem a dezena 13:
  {GAP_EXAMPLE}
- Menor prêmio, prêmio médio ou lista por valor: quem não teve ganhador fica fora do valor, mas é contado, com o
  mesmo período e os mesmos acertos, na coluna "concursos_sem_ganhador". Modelos, para 15 acertos:
  SELECT avg(valor) AS valor_medio, count(valor) AS concursos_com_ganhador,
    sum(ganhadores = 0) AS concursos_sem_ganhador FROM premios WHERE acertos = 15
  SELECT concurso, valor, ganhadores, (SELECT sum(ganhadores = 0) FROM premios WHERE acertos = 15)
    AS concursos_sem_ganhador FROM premios WHERE acertos = 15 AND valor IS NOT NULL ORDER BY valor LIMIT 1
- Quantas vezes acumulou ou ninguém fez 15: SELECT sum(acumulou) AS vezes, count(acumulou) AS total_concursos,
  100.0 * avg(acumulou) AS percentual FROM concursos
- Sequência acumulada: use o modelo de intervalo, com fora sendo
  (SELECT concurso, concurso - row_number() OVER (ORDER BY concurso) AS trecho FROM concursos WHERE acumulou = 1).
- Uma dupla, um trio ou um grupo numa coluna só se chama "dupla", "trio" ou "grupo", nunca "dezena".
- Uma dezena que não saiu nenhuma vez também conta: parta da tabela dezenas quando isso importar.

Campos:
- titulo: o que a resposta mostra, em até 60 letras, sem afirmar o resultado. Escreva "sorteadas", nunca "sortidas".
- calculo: em uma frase simples, o que foi contado e em quais concursos, sem termos técnicos.
- sql: vazio se as tabelas não respondem à pergunta, se ela pedir previsão ou não for sobre a Lotofácil; nesse
  caso diga em calculo, em linguagem comum, que informação falta. Quem lê não é técnico: nunca fale de SQL, consulta,
  tabela, linguagem, código ou desempenho."""


def write_sql(
    text: str, *, previous: str = "", shown: str = "", failed: tuple[str, str] | None = None, session: Any = requests
) -> dict[str, Any]:
    """Pede uma consulta para uma pergunta fora da lista. O SQL devolvido não é confiável."""
    prompt = _with_previous(text, previous)
    if shown:
        prompt = f"Jogo da última resposta, a que \"esse jogo\" se refere: {shown}\n{prompt}"
    if failed:
        prompt += f"\n\nA consulta abaixo falhou. Corrija.\n{failed[0][:2000]}\nErro: {failed[1]}"
    return _ask(SQL_INSTRUCTION, prompt, SQL_SCHEMA, session)
