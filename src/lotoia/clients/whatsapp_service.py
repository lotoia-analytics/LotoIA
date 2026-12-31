from __future__ import annotations

import logging
import random
import re
import time
from collections.abc import Collection
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any
from uuid import uuid4

from lotoia.clients.client_guard import ValidationResult, validate_request
from lotoia.clients.phone_utils import canonical_brazil_phone, phone_lookup_candidates
from lotoia.clients.evolution_client import (
    WHATSAPP_GAMES_FOOTER_LINES,
    EvolutionApiClient,
    GENERATION_ERROR_MESSAGE,
)
from lotoia.clients.constants import TRIAL_GAMES_TOTAL, WELCOME_IMAGE_URL
from lotoia.clients.free_trial import (
    TRIAL_ENDED_MESSAGE,
    TRIAL_UNAVAILABLE_MESSAGE,
    build_trial_menu,
    build_trial_welcome,
    cancel_trial,
    is_ended_trial,
    is_trial_client,
    is_trial_request,
    start_trial,
)
from lotoia.clients.game_expansion import expand_generation_games_for_format
from lotoia.clients.interactive_menu import (
    HELP_MESSAGE,
    HIDDEN_NUMBER_MESSAGE,
    UNREGISTERED_MESSAGE,
    build_custom_quantity_prompt,
    build_format_more_menu_bundle,
    build_quantity_menu_bundle,
    build_quantity_more_menu_bundle,
    clear_awaiting_custom_quantity,
    get_awaiting_custom_quantity_limit,
    is_awaiting_custom_quantity,
    is_greeting,
    is_resultado_request,
    parse_custom_quantity,
    parse_menu_selection,
    plan_generation_targets,
    set_awaiting_custom_quantity,
)
from lotoia.clients.owner_queries import answer_owner, is_bot_command, is_owner
from lotoia.clients.owner_question_log import save_owner_question
from lotoia.clients.message_parser import parse_whatsapp_message
from lotoia.clients.draw_schedule import resolve_open_contest
from lotoia.clients.result_conference_service import ResultConferenceService, parse_contest_number
from lotoia.clients.subscription import SubscriptionFlow, is_subscribe_request
from lotoia.clients.whatsapp_state_repository import WhatsAppStateRepository
from lotoia.clients.repository import ClientRepository
from lotoia.database.database import DEFAULT_DATABASE_PATH
from lotoia.governance.lei15_core_002_sovereign import BATCH_LABEL as LEI15_SOVEREIGN_BATCH_LABEL
from lotoia.generator.engine import generate_ranked_games
from lotoia.operations.contest_games import Card, card_of, client_cards, new_games
from lotoia.operations.pools import is_pool_member
from lotoia.public.persistence import GenerationEventRepository, LeadRepository
from lotoia.public.services import normalize_whatsapp

logger = logging.getLogger(__name__)

_PROCESSED_MESSAGE_IDS: dict[str, datetime] = {}
_IDEMPOTENCY_TTL = timedelta(hours=6)


def _cleanup_processed_message_ids() -> None:
    cutoff = datetime.now(UTC) - _IDEMPOTENCY_TTL
    expired = [message_id for message_id, seen_at in _PROCESSED_MESSAGE_IDS.items() if seen_at < cutoff]
    for message_id in expired:
        _PROCESSED_MESSAGE_IDS.pop(message_id, None)


def _remember_message_id(message_id: str, *, phone: str = "", text: str = "") -> bool:
    if not message_id:
        return False
    _cleanup_processed_message_ids()
    dedupe_key = f"{phone}:{message_id}" if phone else message_id
    if dedupe_key in _PROCESSED_MESSAGE_IDS:
        return True
    _PROCESSED_MESSAGE_IDS[dedupe_key] = datetime.now(UTC)
    return False


def _resolve_evolution_sender_jid(key: dict[str, Any], data: dict[str, Any]) -> str:
    """Prefer real @s.whatsapp.net JID over WhatsApp @lid identifiers.

    O campo `sender` do envelope é o número do próprio bot, nunca o de quem escreveu.
    """
    candidates = [
        str(candidate or "")
        for candidate in (
            key.get("remoteJid"),
            key.get("remoteJidAlt"),
            key.get("senderPn"),
            data.get("remoteJid"),
            data.get("sender"),
        )
    ]
    with_phone = [candidate for candidate in candidates if candidate and "@lid" not in candidate]
    return next(iter(with_phone or filter(None, candidates)), "")


def _normalize_evolution_data(payload: dict[str, Any]) -> dict[str, Any]:
    raw_data = payload.get("data")
    if isinstance(raw_data, list) and raw_data:
        first = raw_data[0]
        return dict(first) if isinstance(first, dict) else {}
    if isinstance(raw_data, dict):
        return dict(raw_data)
    return dict(payload)


def _unwrap_message_dict(message: dict[str, Any]) -> dict[str, Any]:
    current = dict(message or {})
    for _ in range(4):
        nested = current.get("message")
        if isinstance(nested, dict):
            current = dict(nested)
            continue
        for wrapper in ("ephemeralMessage", "viewOnceMessage", "editedMessage", "documentWithCaptionMessage"):
            wrapped = current.get(wrapper)
            if isinstance(wrapped, dict) and isinstance(wrapped.get("message"), dict):
                current = dict(wrapped["message"])
                break
        else:
            break
    return current


def _extract_message_text(message: dict[str, Any], data: dict[str, Any], payload: dict[str, Any]) -> str:
    unwrapped = _unwrap_message_dict(message)
    candidates = [
        unwrapped.get("conversation"),
        dict(unwrapped.get("extendedTextMessage") or {}).get("text"),
        dict(unwrapped.get("imageMessage") or {}).get("caption"),
        dict(unwrapped.get("videoMessage") or {}).get("caption"),
        dict(unwrapped.get("listResponseMessage") or {}).get("title"),
        dict(unwrapped.get("buttonsResponseMessage") or {}).get("selectedDisplayText"),
        dict(unwrapped.get("templateButtonReplyMessage") or {}).get("selectedDisplayText"),
        data.get("text"),
        data.get("messageText"),
        data.get("content"),
        data.get("body"),
        payload.get("text"),
        payload.get("content"),
    ]
    for candidate in candidates:
        text = str(candidate or "").strip()
        if text:
            return text
    return ""


_NON_PRIVATE_JID_SUFFIXES = ("@g.us", "@broadcast", "@newsletter")
_STRANGER_KEYWORDS = re.compile(r"loto\s*ia|loto\s*f[aá]cil", re.IGNORECASE)


def _is_non_private_chat(key: dict[str, Any], data: dict[str, Any]) -> bool:
    """Grupos, listas/status e canais: o bot só conversa em particular."""
    jids = (key.get("remoteJid"), key.get("remoteJidAlt"), data.get("remoteJid"))
    return any(str(jid or "").endswith(_NON_PRIVATE_JID_SUFFIXES) for jid in jids)


def extract_evolution_payload(payload: dict[str, Any]) -> dict[str, Any]:
    data = _normalize_evolution_data(payload)
    key = dict(data.get("key") or {})
    from_me = bool(key.get("fromMe") or data.get("fromMe") or payload.get("fromMe"))
    remote_jid = _resolve_evolution_sender_jid(key, data)
    hidden_jid = remote_jid if remote_jid.endswith("@lid") else ""
    phone = "" if hidden_jid else re.sub(r"\D", "", remote_jid.split("@", maxsplit=1)[0])
    if not phone and not hidden_jid:
        phone = re.sub(r"\D", "", str(data.get("number") or ""))
    message = dict(data.get("message") or {})
    is_poll_update = bool(message.get("pollUpdateMessage"))
    list_reply = dict(message.get("listResponseMessage") or {})
    button_reply = dict(message.get("buttonsResponseMessage") or {})
    template_reply = dict(message.get("templateButtonReplyMessage") or {})
    single_select = dict(list_reply.get("singleSelectReply") or {})
    selection_id = str(
        single_select.get("selectedRowId")
        or button_reply.get("selectedButtonId")
        or template_reply.get("selectedId")
        or ""
    )
    text = _extract_message_text(message, data, payload)
    message_id = str(
        key.get("id")
        or data.get("id")
        or data.get("messageId")
        or payload.get("message_id")
        or ""
    )
    return {
        "phone": phone,
        "hidden_jid": hidden_jid,
        "text": str(text).strip(),
        "selection_id": selection_id,
        "message_id": message_id,
        "from_me": from_me,
        "is_poll_update": is_poll_update,
        "is_non_private_chat": _is_non_private_chat(key, data),
    }


def format_games_whatsapp_message(
    *,
    quantidade: int,
    games: list[dict[str, Any]],
    targets: list[tuple[int, int]],
) -> str:
    if len(targets) > 1:
        formats_label = " e ".join(f"{formato}D" for formato, _ in targets)
        lines = [f"🎯 *Seus jogos LotoIA — {formats_label}*", ""]
    else:
        formato = int(targets[0][0])
        lines = [f"🎯 *Seus jogos LotoIA — {formato}D*", ""]

    for index, game in enumerate(games, start=1):
        numbers = sorted(
            int(number)
            for number in game.get("cartao_validado_lei15a", [])
            or game.get("numbers", [])
            or game.get("final_card_numbers", [])
        )
        formatted_numbers = " ".join(f"{number:02d}" for number in numbers)
        formato_label = int(game.get("formato_cartao") or targets[0][0])
        if len(targets) > 1:
            lines.append(f"Jogo {index:02d} ({formato_label}D):\n{formatted_numbers}")
        else:
            lines.append(f"Jogo {index:02d}:\n{formatted_numbers}")
    lines.extend(["", *WHATSAPP_GAMES_FOOTER_LINES])
    return "\n".join(lines)


def generate_whatsapp_games(
    *,
    targets: list[tuple[int, int]],
    phone: str,
    client_name: str = "Cliente",
    known: Collection[Card] = (),
    db_path: Path = DEFAULT_DATABASE_PATH,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Gera e grava os jogos, sem nenhum dos que estão em `known`."""
    quantidade = sum(qty for _, qty in targets)
    seed = random.randint(1, 999999)
    started_at = time.time()
    round_seeds = iter(range(seed, seed + 1_000_000))

    def generate(formato: int, missing: int) -> list[dict[str, Any]]:
        base_games = generate_ranked_games(
            total_games=missing,
            seed=next(round_seeds),
            ml_enabled=False,
            batch_label=LEI15_SOVEREIGN_BATCH_LABEL,
        )
        expanded = expand_generation_games_for_format(base_games, formato)
        return [{**game, "formato_cartao": formato} for game in expanded]

    games: list[dict[str, Any]] = []
    for formato, qty in targets:
        taken = {*known, *map(card_of, games)}
        games += new_games(partial(generate, int(formato)), int(qty), taken)
    execution_time_ms = (time.time() - started_at) * 1000
    ranking_score = float(
        sum(float(game.get("final_score", {}).get("final_score", 0) or 0) for game in games) / max(len(games), 1)
        if games
        else 0.0
    )
    normalized_phone = normalize_whatsapp(phone)
    lead_repo = LeadRepository(db_path)
    lead = lead_repo.find_by_first_name_and_whatsapp(client_name, normalized_phone)
    if lead is None:
        lead = lead_repo.insert(
            first_name=client_name,
            whatsapp=normalized_phone,
            source="whatsapp_bot",
            ip_hash="",
            user_agent="whatsapp_bot",
        )
    generation_repo = GenerationEventRepository(db_path)
    generation_event = generation_repo.insert(
        lead_id=int(lead["id"]),
        generated_games=games,
        ml_enabled=False,
        seed=seed,
        strategy="whatsapp_statistical_v1",
        ranking_score=ranking_score,
        execution_time_ms=execution_time_ms,
        origin="whatsapp_bot",
        generation_mode="whatsapp_hybrid_statistical_v1",
        context={
            "targets": [{"formato": int(formato), "quantidade": int(qty)} for formato, qty in targets],
            "quantidade": int(quantidade),
            "source": "whatsapp_bot",
        },
        first_name=client_name,
        whatsapp=normalized_phone,
    )
    return games, generation_event


def _mask_digits(text: str) -> str:
    """Quem está assinando pode mandar o CPF fora de hora; ele não vai para os registros."""
    return re.sub(r"\d", "#", text)


def _resolve_reply_phone(repository: ClientRepository, phone: str) -> str:
    client = repository.get_by_phone(phone)
    if client:
        return str(client.get("phone") or phone)
    try:
        return canonical_brazil_phone(phone)
    except ValueError:
        return re.sub(r"\D", "", str(phone or ""))


def process_whatsapp_webhook(
    payload: dict[str, Any],
    *,
    db_path: Path = DEFAULT_DATABASE_PATH,
) -> dict[str, Any]:
    extracted = extract_evolution_payload(payload)
    phone = str(extracted.get("phone") or "")
    text = str(extracted.get("text") or "")
    message_id = str(extracted.get("message_id") or "")

    if extracted.get("from_me"):
        return {
            "status": "ignored",
            "reason": "from_me",
            "phone": phone,
        }

    if extracted.get("is_non_private_chat"):
        return {
            "status": "ignored",
            "reason": "non_private_chat",
        }

    if extracted.get("is_poll_update"):
        return {
            "status": "ignored",
            "reason": "poll_update",
            "phone": phone,
        }

    hidden_jid = str(extracted.get("hidden_jid") or "")
    if message_id and _remember_message_id(message_id, phone=phone or hidden_jid, text=text):
        return {
            "status": "ignored",
            "reason": "duplicate_message",
            "message_id": message_id,
            "phone": phone,
        }

    if hidden_jid:
        return _reply_to_hidden_number(hidden_jid, text, db_path=db_path)

    if not phone:
        return {"status": "error", "error_code": "INVALID_PAYLOAD", "message": "Telefone não identificado no payload."}

    repository = ClientRepository(db_path)
    reply_phone = _resolve_reply_phone(repository, phone)
    client_status = repository.get_client_status(phone)
    selection_id = str(extracted.get("selection_id") or "")
    subscription = SubscriptionFlow(reply_phone, client=client_status, db_path=db_path).handle(text)
    if subscription is not None:
        return subscription

    state_repo = WhatsAppStateRepository(db_path)
    if is_owner(phone) and text and not selection_id and not is_bot_command(text):
        # A pergunta encerra um RESULTADO ou uma quantidade que tenha ficado pela metade.
        if state_repo.is_awaiting_concurso(reply_phone):
            state_repo.clear_awaiting_concurso(reply_phone)
        clear_awaiting_custom_quantity(phone)
        answer = answer_owner(text, db_path=db_path)
        save_owner_question(text, answer, db_path=db_path)
        return {"status": "ok", "phone": reply_phone, "message": answer}

    result_conference = ResultConferenceService(db_path)
    contest_number = parse_contest_number(text)
    awaiting_concurso = state_repo.is_awaiting_concurso(reply_phone)

    ended_trial = is_ended_trial(client_status)

    # A primeira mensagem, seja qual for (até TESTE), recebe só a apresentação; o teste começa
    # quando a pessoa pede depois dela. Sai uma vez só: o número também recebe conversas pessoais.
    if not client_status and text and not awaiting_concurso and state_repo.claim_first_contact(reply_phone):
        return {"status": "prompt", "phone": phone, "message": UNREGISTERED_MESSAGE, "first_contact": reply_phone}

    if (
        (not client_status or ended_trial)
        and not awaiting_concurso
        and not is_trial_request(text)
        and not _STRANGER_KEYWORDS.search(text)
    ):
        return {
            "status": "ignored",
            "reason": "unregistered_without_keyword",
            "phone": phone,
        }

    if (not client_status or ended_trial) and not is_trial_request(text) and is_pool_member(phone, db_path):
        # O amigo que comenta o bolão fala com o dono; o robô não entra na conversa.
        return {"status": "ignored", "reason": "pool_member", "phone": phone}

    if is_trial_request(text):
        if not client_status:
            return _start_trial(phone=phone, db_path=db_path)
        is_active = (
            str(client_status.get("status") or "") == "ativo"
            and int(client_status.get("dias_restantes") or 0) > 0
        )
        if ended_trial or not (is_active or is_trial_client(client_status)):
            return {
                "status": "error",
                "error_code": "TRIAL_UNAVAILABLE",
                "phone": phone,
                "message": TRIAL_UNAVAILABLE_MESSAGE,
            }

    if ended_trial and not awaiting_concurso:
        return {"status": "error", "error_code": "TRIAL_ENDED", "phone": phone,
                "message": TRIAL_ENDED_MESSAGE}

    if awaiting_concurso or (contest_number is not None and contest_number >= 1000):
        if contest_number is None:
            if is_resultado_request(text):
                return {
                    "status": "prompt",
                    "phone": reply_phone,
                    "message": result_conference.get_prompt_for_phone(phone),
                }
            return {
                "status": "prompt",
                "phone": reply_phone,
                "message": (
                    "Não entendi o número do concurso.\n\n"
                    + result_conference.get_prompt_for_phone(phone)
                ),
            }
        try:
            message = result_conference.build_message_for_phone(contest_number=contest_number, phone=phone)
        except Exception as exc:  # noqa: BLE001 - user-facing WhatsApp boundary
            logger.exception(
                "WHATSAPP_RESULTADO_ERROR phone=%s contest=%s error=%s",
                reply_phone,
                contest_number,
                exc,
            )
            message = (
                f"⚠️ Não foi possível consultar o concurso {contest_number} agora.\n\n"
                "Tente novamente em instantes ou digite RESULTADO."
            )
        try:
            state_repo.clear_awaiting_concurso(reply_phone)
        except Exception as exc:  # noqa: BLE001 - response must not fail on state reset
            logger.exception("WHATSAPP_STATE_CLEAR_ERROR phone=%s error=%s", reply_phone, exc)
        logger.info(
            "WHATSAPP_RESULTADO_CONFERENCIA phone=%s contest=%s chars=%s",
            reply_phone,
            contest_number,
            len(message),
        )
        return {"status": "ok", "phone": reply_phone, "message": message}

    if is_resultado_request(text):
        try:
            state_repo.set_awaiting_concurso(reply_phone)
        except Exception as exc:  # noqa: BLE001 - prompt must not fail on state persistence
            logger.exception("WHATSAPP_STATE_SAVE_ERROR phone=%s error=%s", reply_phone, exc)
        logger.info("WHATSAPP_RESULTADO_PROMPT phone=%s text=%r", reply_phone, _mask_digits(text))
        return {
            "status": "prompt",
            "phone": reply_phone,
            "message": result_conference.get_prompt_for_phone(phone),
        }

    menu_parsed = parse_menu_selection(selection_id, text=text, phone=phone)
    parsed = parse_whatsapp_message(text)

    if is_awaiting_custom_quantity(phone):
        saldo_hoje = int(get_awaiting_custom_quantity_limit(phone) or 0)
        quantidade = parse_custom_quantity(text)
        if quantidade is None:
            return {
                "status": "error",
                "error_code": "INVALID_CUSTOM_QUANTITY",
                "phone": phone,
                "message": build_custom_quantity_prompt(saldo_hoje=saldo_hoje),
            }
        clear_awaiting_custom_quantity(phone)
        parsed = {"quantidade": quantidade, "formato": None}

    if menu_parsed and menu_parsed.get("next_menu") == "await_custom_quantity":
        if not client_status:
            return {
                "status": "error",
                "error_code": "CLIENT_NOT_FOUND",
                "phone": phone,
                "message": UNREGISTERED_MESSAGE,
            }
        saldo_hoje = int(client_status.get("saldo_hoje", 0) or 0)
        set_awaiting_custom_quantity(phone, saldo_hoje)
        return {
            "status": "prompt",
            "phone": phone,
            "message": build_custom_quantity_prompt(saldo_hoje=saldo_hoje),
        }

    if menu_parsed and menu_parsed.get("next_menu") == "quantity_more":
        if not client_status:
            return {
                "status": "error",
                "error_code": "CLIENT_NOT_FOUND",
                "phone": phone,
                "message": UNREGISTERED_MESSAGE,
            }
        return {
            "status": "menu",
            "phone": phone,
            "menu_bundle": build_quantity_more_menu_bundle(client_status=client_status),
            "message": HELP_MESSAGE,
        }

    if menu_parsed and menu_parsed.get("next_menu") == "format_more":
        if not client_status:
            return {
                "status": "error",
                "error_code": "CLIENT_NOT_FOUND",
                "phone": phone,
                "message": UNREGISTERED_MESSAGE,
            }
        quantidade = int(menu_parsed["quantidade"])
        return {
            "status": "menu_format",
            "phone": phone,
            "quantidade": quantidade,
            "menu_bundle": build_format_more_menu_bundle(quantidade=quantidade, client_status=client_status),
            "message": HELP_MESSAGE,
        }

    if menu_parsed and menu_parsed.get("quantidade") is not None:
        parsed = menu_parsed
    elif menu_parsed and menu_parsed.get("formato") is not None:
        parsed = menu_parsed

    if not parsed:
        if client_status:
            if is_trial_client(client_status):
                return {
                    "status": "prompt",
                    "phone": phone,
                    "message": build_trial_menu(saldo=int(client_status.get("saldo_hoje") or 0)),
                }
            logger.info("MENU_REQUEST phone=%s text=%r greeting=%s", phone, _mask_digits(text), is_greeting(text))
            return {
                "status": "menu",
                "phone": phone,
                "menu_bundle": build_quantity_menu_bundle(client_status=client_status),
                "message": HELP_MESSAGE,
            }
        return {
            "status": "error",
            "error_code": "CLIENT_NOT_FOUND",
            "phone": phone,
            "message": UNREGISTERED_MESSAGE,
        }

    quantidade = int(parsed["quantidade"])
    targets = plan_generation_targets(parsed, client_status=client_status)
    validation_formato = int(targets[0][0]) if len(targets) == 1 else int(parsed.get("formato") or 15)
    validation = validate_request(phone, validation_formato, quantidade, db_path=db_path)
    if not validation.ok:
        if validation.error_code == "CLIENT_NOT_FOUND":
            logger.warning("CLIENT_NOT_FOUND extracted_phone=%s message=%r", phone, _mask_digits(text))
        return {
            "status": "error",
            "error_code": validation.error_code,
            "phone": phone,
            "message": UNREGISTERED_MESSAGE if validation.error_code == "CLIENT_NOT_FOUND" else validation.message,
        }

    try:
        return _execute_valid_generation(
            phone=phone,
            validation=validation,
            targets=targets,
            db_path=db_path,
        )
    except Exception as exc:  # noqa: BLE001 - surfaced to WhatsApp delivery layer
        logger.exception("GENERATION_ERROR for phone=%s: %s", phone, exc)
        return {
            "status": "error",
            "error_code": "GENERATION_ERROR",
            "phone": phone,
            "message": GENERATION_ERROR_MESSAGE,
        }


def _reply_to_hidden_number(jid: str, text: str, *, db_path: Path) -> dict[str, Any]:
    """Às vezes o WhatsApp manda só um código (@lid) no lugar do telefone.

    Dá para responder à conversa, mas não para cadastrar: o código não é um número de telefone.
    """
    logger.warning("WHATSAPP_HIDDEN_NUMBER jid=%s", jid)
    contact = f"m:lid:{re.sub(r'[^0-9]', '', jid)}"
    first_contact = bool(text) and WhatsAppStateRepository(db_path).claim_first_contact(contact)
    if first_contact:
        return {"status": "prompt", "phone": jid, "message": UNREGISTERED_MESSAGE, "first_contact": contact}
    if is_trial_request(text) or is_subscribe_request(text):
        return {"status": "prompt", "phone": jid, "message": HIDDEN_NUMBER_MESSAGE}
    if _STRANGER_KEYWORDS.search(text):
        return {"status": "prompt", "phone": jid, "message": UNREGISTERED_MESSAGE}
    return {"status": "ignored", "reason": "unregistered_without_keyword", "phone": jid}


def _start_trial(*, phone: str, db_path: Path) -> dict[str, Any]:
    client = start_trial(phone, db_path=db_path)
    if client is None:
        return {"status": "error", "error_code": "TRIAL_UNAVAILABLE", "phone": phone,
                "message": TRIAL_UNAVAILABLE_MESSAGE}
    try:
        result = _execute_valid_generation(
            phone=phone,
            validation=ValidationResult(ok=True, client=client, quantidade=TRIAL_GAMES_TOTAL),
            targets=[(15, TRIAL_GAMES_TOTAL)],
            db_path=db_path,
        )
    except Exception as exc:  # noqa: BLE001 - surfaced to WhatsApp delivery layer
        logger.exception("TRIAL_START_ERROR phone=%s error=%s", phone, exc)
        cancel_trial(int(client["id"]), db_path=db_path)
        return {"status": "error", "error_code": "GENERATION_ERROR", "phone": phone,
                "message": GENERATION_ERROR_MESSAGE}
    result["message"] = build_trial_welcome(
        games_message=str(result["message"]), contest=result.get("concurso_alvo")
    )
    result["trial_started"] = True
    return result


def _execute_valid_generation(
    *,
    phone: str,
    validation: ValidationResult,
    targets: list[tuple[int, int]],
    db_path: Path,
) -> dict[str, Any]:
    client = dict(validation.client or {})
    quantidade = int(validation.quantidade or 0)
    concurso_alvo = resolve_open_contest(db_path)
    games, generation_event = generate_whatsapp_games(
        targets=targets,
        phone=phone,
        client_name=str(client.get("name") or "Cliente"),
        known=client_cards(int(client["id"]), concurso_alvo, db_path),
        db_path=db_path,
    )
    log_formato = max(formato for formato, _ in targets)
    repository = ClientRepository(db_path)
    client_generation = repository.log_client_generation(
        client_id=int(client["id"]),
        phone=phone,
        formato=log_formato,
        quantidade=quantidade,
        jogos=games,
        generation_event_id=int(generation_event.get("id") or 0) or None,
        concurso_alvo=concurso_alvo,
    )
    if not is_trial_client(client):
        # Jogos do teste não descontam do saldo do dia de quem assinar em seguida.
        repository.increment_daily_usage(int(client["id"]), quantidade=quantidade)
    response_message = format_games_whatsapp_message(
        quantidade=quantidade,
        games=games,
        targets=targets,
    )
    return {
        "status": "ok",
        "phone": normalize_whatsapp(phone),
        "message": response_message,
        "games": games,
        "quantidade": quantidade,
        "formato": log_formato if len(targets) == 1 else None,
        "formatos": [formato for formato, _ in targets],
        "targets": [{"formato": formato, "quantidade": qty} for formato, qty in targets],
        "generation_event_id": generation_event.get("id"),
        "concurso_alvo": concurso_alvo,
        "client_generation_id": client_generation.get("id"),
        "trace_id": f"wa-{uuid4().hex[:12]}",
    }


def activate_client(
    *,
    phone: str,
    plan: str,
    valor_pago: float,
    name: str = "",
    payment_id: str = "",
    db_path: Path = DEFAULT_DATABASE_PATH,
) -> dict[str, Any]:
    repository = ClientRepository(db_path)
    client = repository.activate_client(
        phone=phone, plan=plan, valor_pago=valor_pago, name=name, payment_id=payment_id
    )
    return {
        "status": "ok",
        "client": {
            "id": client.get("id"),
            "phone": client.get("phone"),
            "name": client.get("name"),
            "plan": client.get("plan"),
            "formato_maximo": client.get("formato_maximo"),
            "data_expiracao": client.get("data_expiracao").isoformat()
            if isinstance(client.get("data_expiracao"), datetime)
            else str(client.get("data_expiracao") or ""),
            "status": client.get("status"),
        },
    }


def get_client_status(phone: str, *, db_path: Path = DEFAULT_DATABASE_PATH) -> dict[str, Any] | None:
    repository = ClientRepository(db_path)
    return repository.get_client_status(phone)


def _send_text_with_phone_fallback(client: EvolutionApiClient, phone: str, message: str) -> bool:
    candidates = phone_lookup_candidates(phone) if phone and not phone.endswith("@lid") else []
    ordered = list(dict.fromkeys([*candidates, phone]))
    for candidate in ordered:
        if not candidate:
            continue
        for attempt in range(2):
            if client.send_text(str(candidate), message):
                return True
            if attempt == 0:
                time.sleep(0.6)
    return False


def deliver_whatsapp_webhook(
    payload: dict[str, Any],
    *,
    db_path: Path = DEFAULT_DATABASE_PATH,
    evolution_client: EvolutionApiClient | None = None,
) -> dict[str, Any]:
    """Process webhook payload and deliver the response via Evolution API."""
    result = dict(process_whatsapp_webhook(payload, db_path=db_path))
    status = str(result.get("status", "") or "")
    phone = str(result.get("phone") or "")
    client = evolution_client or EvolutionApiClient()
    delivered = False
    delivery_error = ""

    if status == "ignored":
        result["delivered"] = False
        result["delivery_skipped"] = True
        return result

    try:
        response_message = str(result.get("message") or "").strip()
        if status == "ok" and phone and result.get("games"):
            if response_message:
                delivered = _send_text_with_phone_fallback(client, phone, response_message)
            else:
                delivered = client.send_games(
                    phone,
                    list(result.get("games") or []),
                    int(result.get("formato") or 15),
                )
        elif status == "ok" and phone and response_message:
            delivered = all(
                _send_text_with_phone_fallback(client, phone, message)
                for message in (response_message, *(result.get("extra_messages") or ()))
            )
        elif status in {"menu", "menu_confirm", "menu_format"} and phone and result.get("menu_bundle"):
            delivered = client.send_menu_bundle(phone, dict(result.get("menu_bundle") or {}))
            if not delivered and str(result.get("message") or "").strip():
                delivered = _send_text_with_phone_fallback(client, phone, str(result.get("message") or ""))
        elif phone and response_message == UNREGISTERED_MESSAGE:
            # Boas-vindas com a logo; se a imagem falhar, vai só o texto.
            delivered = client.send_image(phone, WELCOME_IMAGE_URL, response_message) or _send_text_with_phone_fallback(
                client, phone, response_message
            )
        elif phone and str(result.get("message") or "").strip():
            delivered = _send_text_with_phone_fallback(client, phone, str(result.get("message") or ""))
        if not delivered and phone and status in {"ok", "menu", "menu_confirm", "menu_format", "error", "prompt"}:
            delivery_error = client.last_error_message or "EVOLUTION_DELIVERY_FAILED"
            logger.error(
                "EVOLUTION_DELIVERY_FAILED phone=%s status=%s text=%r error=%s",
                phone,
                status,
                response_message[:120],
                delivery_error,
            )
            if status == "ok" and result.get("games"):
                logger.error(
                    "EVOLUTION_ERROR: jogos gerados mas não entregues para %s (%s)",
                    phone,
                    delivery_error,
                )
    except Exception as exc:  # noqa: BLE001 - webhook must remain stable
        delivery_error = str(exc)
        logger.exception("EVOLUTION_ERROR during delivery for phone=%s: %s", phone, exc)

    if not delivered and result.get("first_contact"):
        # Sem isto, uma falha de envio deixaria a pessoa sem as boas-vindas para sempre.
        WhatsAppStateRepository(db_path).release_first_contact(str(result["first_contact"]))

    result["delivered"] = delivered
    if delivery_error:
        result["delivery_error"] = delivery_error
    return result
