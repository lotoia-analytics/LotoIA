from __future__ import annotations

from lotoia.clients.constants import PLAN_PRICE_LABEL

MENU_CURIOSO = (
    "👋 Olá! Sou a LotoIA.\n"
    "Análise estatística real da Lotofácil.\n\n"
    "O que você quer ver?\n\n"
    "📊 RESULTADO   → conferência por concurso\n"
    "⏳ ATRASADAS   → dezenas que mais faltam\n"
    "📈 FREQUENTES  → dezenas que mais saem\n"
    "🏆 SCORE       → desempenho do núcleo LotoIA\n"
    "🔍 CONFERIR    → confira seu jogo (3 grátis)\n\n"
    "Digite qualquer opção acima! 👆"
)

CONFERIR_PROMPT = (
    "🔍 Conferência de jogo\n\n"
    "Envie as 15 dezenas do seu jogo.\n"
    "Exemplo: 01 03 05 07 09 11 13 15 17 19 20 21 22 23 24"
)

GERAR_CURIOSO_MESSAGE = (
    "🎯 Para gerar jogos seja assinante LotoIA!\n\n"
    f"📊 Plano LotoIA — {PLAN_PRICE_LABEL}\n"
    "Até 30 jogos por dia, de 15 dezenas\n"
    "👉 www.lotoia.chat\n\n"
    "Após assinar, volte aqui e gere seus jogos direto no Messenger. 🚀"
)

PLANOS_MESSAGE = (
    f"📊 Plano LotoIA — {PLAN_PRICE_LABEL}\n\n"
    "• Até 30 jogos por dia, de 15 dezenas\n"
    "• Acesso por 30 dias, sem cobrança automática\n\n"
    "👉 www.lotoia.chat"
)


def menu_cliente_ativo(*, nome: str, plano: str, jogos_hoje: int, saldo_hoje: int) -> str:
    display_name = str(nome or "Cliente").strip() or "Cliente"
    return (
        f"🤖 LotoIA — Bem-vindo de volta, {display_name}!\n\n"
        "📊 RESULTADO   → conferência por concurso\n"
        "⏳ ATRASADAS   → dezenas que mais faltam\n"
        "📈 FREQUENTES  → dezenas que mais saem\n"
        "🏆 SCORE       → desempenho do núcleo LotoIA\n"
        "🔍 CONFERIR    → confira qualquer jogo\n"
        "🎯 GERAR       → ex: 10 ou 5x15D\n\n"
        f"Plano: LotoIA | Jogos hoje: {jogos_hoje}/30 | Saldo: {saldo_hoje}"
    )
