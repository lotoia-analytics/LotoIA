from __future__ import annotations

import pytest

from lotoia.clients.interactive_menu import (
    allowed_formats_for_client,
    build_confirm_menu_bundle,
    build_quantity_menu_bundle,
    build_welcome_text,
    clear_awaiting_custom_quantity,
    is_awaiting_custom_quantity,
    is_greeting,
    parse_custom_quantity,
    parse_menu_selection,
    plan_generation_targets,
    set_awaiting_custom_quantity,
)
from lotoia.clients.message_parser import parse_whatsapp_message


def test_build_quantity_menu_bundle_is_text_only() -> None:
    bundle = build_quantity_menu_bundle(
        client_status={
            "plan": "basico",
            "formato_maximo": 15,
            "saldo_hoje": 30,
        }
    )
    assert bundle["text_only"] is True
    assert "Quantos jogos você quer?" in bundle["text_fallback"]
    assert "Toque" not in bundle["text_fallback"]


def test_welcome_text_for_client_with_larger_cards() -> None:
    text = build_welcome_text(client_status={"plan": "pro", "formato_maximo": 18, "saldo_hoje": 30})
    assert text == (
        "👋 Olá! Aqui é a *LotoIA*\n\n"
        "Você tem *30 jogos* para pedir hoje.\n\n"
        "*Quantos jogos você quer?*\n"
        "Mande só o número: *5*, *10*, *20* ou *30*.\n"
        "Os cartões vêm com 15 dezenas.\n\n"
        "*Quer cartões de 18 dezenas?*\n"
        "Mande a quantidade, um x e o tamanho. Exemplo: *5x18D*\n\n"
        "Para ver seus acertos, digite *RESULTADO*."
    )


def test_welcome_text_in_first_days_only_offers_15() -> None:
    text = build_welcome_text(
        client_status={"plan": "completo", "formato_maximo_efetivo": 15, "dias_trial_restantes": 7, "saldo_hoje": 30}
    )
    assert "Os cartões vêm com 15 dezenas." in text
    assert "Quer cartões" not in text


@pytest.mark.parametrize("formato", [15, 16, 17, 18, 19, 20])
@pytest.mark.parametrize("saldo", [1, 3, 5, 7, 12, 25, 30])
def test_welcome_text_only_teaches_requests_the_bot_accepts(formato: int, saldo: int) -> None:
    client_status = {"formato_maximo_efetivo": formato, "saldo_hoje": saldo}
    text = build_welcome_text(client_status=client_status)
    assert "R$" not in text
    numbers = [part for part in text.split("*")[1::2] if part.isdigit()]
    examples = [part for part in text.split("*")[1::2] if part.endswith("D")]
    assert numbers
    assert len(examples) == (1 if formato > 15 else 0)
    for request in numbers + examples:
        parsed = parse_whatsapp_message(request)
        assert parsed is not None
        assert parsed["quantidade"] <= saldo
        assert parsed["formato"] == (formato if request in examples else None)


def test_allowed_formats_for_client() -> None:
    assert allowed_formats_for_client({"formato_maximo_efetivo": 15}) == [15]
    assert allowed_formats_for_client({"formato_maximo_efetivo": 20}) == [15, 20]
    assert allowed_formats_for_client({"formato_maximo": 18}) == [15, 18]
    assert allowed_formats_for_client(None) == [15]


@pytest.mark.parametrize("formato_maximo", [15, 16, 18, 20])
def test_quantity_alone_generates_only_15(formato_maximo: int) -> None:
    assert plan_generation_targets(
        {"quantidade": 10, "formato": None},
        client_status={"formato_maximo": formato_maximo},
    ) == [(15, 10)]


def test_larger_cards_only_when_requested() -> None:
    assert plan_generation_targets(
        {"quantidade": 5, "formato": 18},
        client_status={"formato_maximo": 18},
    ) == [(18, 5)]


def test_build_confirm_menu_bundle_has_gerar_jogos() -> None:
    bundle = build_confirm_menu_bundle(
        quantidade=10,
        client_status={"plan": "completo", "formato_maximo_efetivo": 20, "saldo_hoje": 30},
    )
    buttons = bundle["buttons_payload"]["buttons"]
    assert buttons[0]["displayText"] == "Gerar Jogos"
    assert buttons[0]["id"] == "gen:10:15"


def test_is_greeting() -> None:
    assert is_greeting("olá")
    assert is_greeting("ola")
    assert is_greeting("Oi!")
    assert not is_greeting("5 jogos de 15D")


def test_selection_id_from_text_accepts_flexible_format_messages() -> None:
    assert parse_menu_selection("", text="2x18D", phone="5511999999999") == {
        "quantidade": 2,
        "formato": 18,
    }
    assert parse_menu_selection("", text="03", phone="5511999999999") == {
        "quantidade": 3,
        "formato": None,
    }
    assert parse_menu_selection("", text="3 Jogo 18D", phone="5511999999999") == {
        "quantidade": 3,
        "formato": 18,
    }


def test_parse_menu_selection_fixed_and_custom() -> None:
    assert parse_menu_selection("qty:10", phone="5511999999999") == {
        "quantidade": 10,
        "formato": None,
    }
    assert parse_menu_selection("qty:custom", phone="5511999999999") == {
        "next_menu": "await_custom_quantity",
    }
    assert parse_menu_selection("gen:5:15", phone="5511999999999") == {"quantidade": 5, "formato": 15}


def test_parse_custom_quantity() -> None:
    assert parse_custom_quantity("3") == 3
    assert parse_custom_quantity("3 jogos") == 3
    assert parse_custom_quantity("olá") is None


def test_awaiting_custom_quantity_state() -> None:
    set_awaiting_custom_quantity("5511999999999", 30)
    assert is_awaiting_custom_quantity("5511999999999") is True
    clear_awaiting_custom_quantity("5511999999999")
    assert is_awaiting_custom_quantity("5511999999999") is False
