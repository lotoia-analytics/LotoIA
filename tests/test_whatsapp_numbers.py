from __future__ import annotations

import re
from pathlib import Path

from lotoia.clients.constants import BLOCKED_MESSAGE, BOT_WHATSAPP, SUPPORT_WHATSAPP_DISPLAY, TRIAL_LINK

COMPANY_TS = Path(__file__).parents[1] / "lotoia-landing" / "lib" / "company.ts"


def _site_value(name: str) -> str:
    match = re.search(rf'{name}: "([^"]+)"', COMPANY_TS.read_text(encoding="utf-8"))
    assert match, name
    return match.group(1)


def test_bot_and_site_use_the_same_numbers() -> None:
    assert _site_value("botWhatsapp") == BOT_WHATSAPP
    assert _site_value("supportWhatsappDisplay") == SUPPORT_WHATSAPP_DISPLAY


def test_trial_goes_to_the_bot_and_blocked_clients_go_to_support() -> None:
    assert BOT_WHATSAPP in TRIAL_LINK
    assert SUPPORT_WHATSAPP_DISPLAY in BLOCKED_MESSAGE
    assert re.sub(r"\D", "", SUPPORT_WHATSAPP_DISPLAY) not in TRIAL_LINK
