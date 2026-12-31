from __future__ import annotations

DEFAULT_PLAN_ID = "completo"

PLANS: dict[str, dict[str, float | int | str]] = {
    DEFAULT_PLAN_ID: {
        "price": 9.90,
        "formato_max": 20,
        "formats": "15D (7 dias) → 15D + 20D",
        "trial_days": 7,
        "trial_formato_max": 15,
        "full_access_days": 23,
        "subscription_days": 30,
    },
}

PLAN_PRICE_LABEL = f"R${float(PLANS[DEFAULT_PLAN_ID]['price']):.2f}".replace(".", ",") + " por mês"

# Planos legados — clientes ativados antes da unificação (somente leitura/enforcement).
LEGACY_PLANS: dict[str, dict[str, float | int | str]] = {
    "basico": {"price": 15.99, "formato_max": 15, "formats": "15D"},
    "plus": {"price": 29.99, "formato_max": 16, "formats": "15D + 16D"},
    "avancado": {"price": 39.99, "formato_max": 17, "formats": "15D + 17D"},
    "pro": {"price": 49.99, "formato_max": 18, "formats": "15D + 18D"},
    "master": {"price": 59.99, "formato_max": 19, "formats": "15D + 19D"},
    "elite": {"price": 69.99, "formato_max": 20, "formats": "15D + 20D"},
}

# Webhooks/checkout antigos continuam ativando o plano único atual.
LEGACY_PLAN_ALIASES: dict[str, str] = {
    plan_id: DEFAULT_PLAN_ID for plan_id in LEGACY_PLANS
}

VALID_QUANTITIES = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 20, 30]
DAILY_LIMIT = 30

# Por enquanto todos os clientes recebem só cartões de 15 dezenas, inclusive nos planos antigos.
# Para voltar a liberar os maiores conforme o plano de cada um, use 20.
MAX_CLIENT_FORMATO = 15

# Teste grátis pelo WhatsApp: fica fora de PLANS para nunca ser vendido nem ativado por pagamento.
TRIAL_PLAN_ID = "teste"
TRIAL_HOURS = 24
# Os jogos do teste saem todos de uma vez, logo no início.
TRIAL_GAMES_TOTAL = 2

OFFICIAL_LANDING_HOST = "www.lotoia.chat"
OFFICIAL_LANDING_URL = f"https://{OFFICIAL_LANDING_HOST}"
WELCOME_IMAGE_URL = f"{OFFICIAL_LANDING_URL}/lotoia-previa.png"
# O bot e o suporte usam números diferentes. Manter iguais aos de lotoia-landing/lib/company.ts.
BOT_WHATSAPP = "5566996870388"
SUPPORT_WHATSAPP_DISPLAY = "(66) 99235-8330"
# Único número que faz consultas em texto livre (owner_queries.py).
OWNER_WHATSAPP = "5566992358330"
TRIAL_LINK = f"https://wa.me/{BOT_WHATSAPP}?text=Ol%C3%A1%2C%20quero%20conhecer%20a%20LotoIA"
BLOCKED_MESSAGE = f"Seu acesso está bloqueado. Fale com o suporte: {SUPPORT_WHATSAPP_DISPLAY}."
SUBSCRIBE_LINE = f"Para assinar por {PLAN_PRICE_LABEL}, responda *ASSINAR*."
