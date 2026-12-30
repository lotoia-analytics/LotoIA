"""Apaga os cadastros do bot feitos ate 30/12/2026, a pedido do dono.

Uso: python scripts/ops/limpar_cadastros_bot.py simular|aplicar bot|bot-e-testes

`bot` apaga clientes, historico, conversas e contatos captados pelo bot.
`bot-e-testes` apaga tambem os contatos de teste do site e do painel.
Os lotes do painel ficam: so perdem o numero e o nome do contato apagado.
Tudo ocorre em uma unica transacao. O registro do GitHub e publico, entao nada
do banco e impresso. Se houver plano ativo, pagamento ou bolao, nada e apagado.
"""

from __future__ import annotations

import os
import sys
from datetime import UTC, datetime

from sqlalchemy import Connection, create_engine, text

# Quem chegar depois do pedido nao entra na limpeza.
CUTOFF = datetime(2026, 12, 30, 18, 1, 34, tzinfo=UTC)
CLIENTS = "SELECT id FROM lotoia_clients WHERE created_at < :cutoff"
BOT_LEADS = "(source IN ('whatsapp_bot', 'messenger') OR messenger_psid IS NOT NULL)"
SCOPES = {"bot": BOT_LEADS, "bot-e-testes": "1 = 1"}
CLIENT_TABLES = (
    "lotoia_client_result_notices",
    "lotoia_client_conference_results",
    "lotoia_client_daily_usage",
    "lotoia_client_generations",
)


def clean(connection: Connection, scope: str) -> None:
    params = {"cutoff": CUTOFF, "now": datetime.now(UTC)}
    leads = f"SELECT id FROM leads WHERE created_at < :cutoff AND {SCOPES[scope]}"

    blocked = connection.execute(
        text(
            "SELECT (SELECT count(*) FROM lotoia_clients WHERE created_at < :cutoff AND data_expiracao > :now)"
            " + (SELECT count(*) FROM lotoia_client_payments) + (SELECT count(*) FROM pool_members)"
        ),
        params,
    ).scalar_one()
    if blocked:
        raise RuntimeError("ha plano ativo, pagamento ou bolao; nada foi apagado")

    for table in CLIENT_TABLES:
        connection.execute(text(f"DELETE FROM {table} WHERE client_id IN ({CLIENTS})"), params)
    connection.execute(text("DELETE FROM lotoia_clients WHERE created_at < :cutoff"), params)
    for table in ("whatsapp_conversation_state", "messenger_conversation_state"):
        connection.execute(text(f"DELETE FROM {table} WHERE updated_at < :cutoff"), params)
    connection.execute(
        text(f"UPDATE generation_events SET whatsapp = '', first_name = '', lead_id = NULL WHERE lead_id IN ({leads})"),
        params,
    )
    connection.execute(text(f"DELETE FROM leads WHERE id IN ({leads})"), params)


def main() -> int:
    if len(sys.argv) != 3 or sys.argv[1] not in ("simular", "aplicar") or sys.argv[2] not in SCOPES:
        print(__doc__)
        return 2
    url = os.environ["DATABASE_URL"].replace("postgresql://", "postgresql+psycopg://", 1)
    # hide_parameters: erros do banco nao levam dados para o registro publico.
    engine = create_engine(url, hide_parameters=True)
    try:
        with engine.connect() as connection:
            clean(connection, sys.argv[2])
            if sys.argv[1] == "aplicar":
                connection.commit()
            else:
                connection.rollback()
    except RuntimeError as error:
        print(error)
        return 1
    except Exception as error:  # noqa: BLE001 - a mensagem do banco pode citar numeros
        print(f"falhou sem apagar nada: {type(error).__name__}")
        return 1
    print(f"modo={sys.argv[1]} escopo={sys.argv[2]} ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
