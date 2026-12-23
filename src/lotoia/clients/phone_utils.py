from __future__ import annotations

from lotoia.public.services import normalize_whatsapp


def canonical_brazil_phone(phone: str) -> str:
    """Prefer E.164-style storage for Brazilian mobiles when possible."""
    normalized = normalize_whatsapp(phone)
    if normalized.startswith("55"):
        return normalized
    if len(normalized) in (10, 11):
        return f"55{normalized}"
    return normalized


def _toggle_ninth_digit(phone: str) -> str:
    """Muitos celulares aparecem no WhatsApp sem o nono dígito que a pessoa digita no site."""
    country, local = ("55", phone[2:]) if phone.startswith("55") and len(phone) > 11 else ("", phone)
    area, number = local[:2], local[2:]
    if len(number) == 9 and number[0] == "9" and number[1] in "6789":
        return f"{country}{area}{number[1:]}"
    if len(number) == 8 and number[0] in "6789":
        return f"{country}{area}9{number}"
    return ""


def mobile_with_ninth_digit(phone: str) -> str:
    """O WhatsApp mostra muitos celulares sem o nono dígito, que os cadastros exigem."""
    longer = _toggle_ninth_digit(phone)
    return longer if len(longer) > len(phone) else phone


def phone_lookup_candidates(phone: str) -> list[str]:
    """Return normalized phone variants for Brazil (with and without country code)."""
    raw = str(phone or "").strip()
    if raw.startswith("m:"):
        return [raw]
    normalized = normalize_whatsapp(phone)
    candidates = [normalized, canonical_brazil_phone(normalized)]
    if normalized.startswith("55") and len(normalized) > 11:
        candidates.append(normalized[2:])
    elif len(normalized) in (10, 11):
        candidates.append(f"55{normalized}")
    candidates.extend([_toggle_ninth_digit(candidate) for candidate in candidates])
    return list(dict.fromkeys(candidate for candidate in candidates if candidate))
