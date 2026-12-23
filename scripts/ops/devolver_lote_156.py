"""Devolve ao painel o lote 156, apagado em 22/12/2026 antes de ser conferido.

Uso: python scripts/ops/devolver_lote_156.py simular|aplicar

Os 17 cartoes vieram da consulta feita ao banco em 22/12/2026, antes de o lote sumir.
A gravacao usa a mesma funcao do painel; o lote recebe um numero novo e mantem a data original.
Se os cartoes ja estiverem no banco, nada e gravado.
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

ORIGINAL_LOT = 156
TARGET_CONTEST = 3861
CREATED_AT = datetime.fromisoformat("2026-12-22 18:50:53.436567+00:00")
CARDS = [
    [int(number) for number in line.split()]
    for line in """
01 02 04 09 10 11 12 13 15 16 17 19 20 23 24
05 06 07 08 09 10 11 14 15 16 18 21 22 23 25
01 02 03 04 05 06 08 12 15 18 19 20 21 22 25
01 03 04 05 07 08 09 13 14 16 17 20 21 24 25
02 03 06 07 09 11 12 13 14 17 18 19 22 23 25
02 03 04 05 06 10 12 13 14 15 16 17 18 21 24
01 05 07 08 09 10 11 12 14 19 20 21 22 23 24
01 03 04 06 07 08 10 11 13 15 18 19 22 23 24
01 02 03 05 06 07 10 11 12 14 16 17 20 22 25
02 05 08 09 11 14 15 16 17 18 19 20 21 23 25
01 04 06 07 09 10 12 13 16 17 18 19 20 21 22
01 02 04 05 06 08 09 13 14 15 18 22 23 24 25
03 04 06 07 11 12 13 15 16 18 20 21 23 24 25
01 02 03 04 05 08 10 14 17 19 21 22 23 24 25
02 03 05 07 09 11 12 13 15 16 17 19 20 22 24
01 02 03 06 08 09 10 11 12 14 15 16 17 18 24
03 04 06 07 08 10 13 14 15 17 19 20 21 23 24
""".strip().splitlines()
]
SPREAD: dict[str, Any] = {'strategy': 'SPREAD_WITHIN_OFFICIAL_PATTERNS',
 'seed': 450758209,
 'candidates': 400,
 'mean_overlap': 8.647,
 'max_overlap': 11,
 'games_within_patterns': 17,
 'pattern_memory': {'version': 'official-patterns-v1',
                    'draws_count': 3860,
                    'first_contest': 1,
                    'last_contest': 3860,
                    'band_coverage': 0.95,
                    'bands': {'repetidas': [7, 11],
                              'soma': [161, 229],
                              'maior_sequencia': [3, 8],
                              'pares': [5, 10],
                              'primos': [3, 8],
                              'baixas': [5, 10],
                              'moldura': [7, 12],
                              'linha_1': [1, 5],
                              'linha_2': [1, 5],
                              'linha_3': [1, 5],
                              'linha_4': [1, 5],
                              'linha_5': [1, 5],
                              'coluna_1': [1, 5],
                              'coluna_2': [1, 5],
                              'coluna_3': [1, 5],
                              'coluna_4': [1, 5],
                              'coluna_5': [1, 5]}}}


def find_lots(db_path: Any) -> list[int]:
    """Lotes que ja tem exatamente estes cartoes."""
    from lotoia.operations.lot_cards import load_lot_cards

    wanted = [tuple(card) for card in CARDS]
    return [lot.lot_id for lot in load_lot_cards(db_path) if list(lot.cards) == wanted]


def restore(app: Any) -> int:
    from lotoia.database.database import GenerationEvent, get_session

    persisted = app._persist_clean_law15_generation_history(
        result={
            "games": [{"numbers": card, "final_card_numbers": card} for card in CARDS],
            "requested_count": len(CARDS),
            "seed": SPREAD["seed"],
            "spread_generation": SPREAD,
            "target_contest": TARGET_CONTEST,
            "user_target_contest": TARGET_CONTEST,
            "user_selected_target": True,
        },
        selected_card_format=15,
    )
    lot_id = int(persisted.get("generation_event_id") or 0)
    if not lot_id:
        raise RuntimeError(f"o painel recusou a gravacao: {persisted}")
    with get_session(app.DB_PATH) as session:
        event = session.get(GenerationEvent, lot_id)
        event.created_at = CREATED_AT
        event.context_json = {**dict(event.context_json), "restored_from_lot": ORIGINAL_LOT}
        session.commit()
    if find_lots(app.DB_PATH) != [lot_id]:
        raise RuntimeError(f"o lote {lot_id} nao ficou igual ao original")
    return lot_id


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in ("simular", "aplicar"):
        print(__doc__)
        return 2

    from dashboard import institutional_app as app

    existing = find_lots(app.DB_PATH)
    print(f"cartoes={len(CARDS)} ja_no_banco={existing}")
    if existing or sys.argv[1] == "simular":
        return 0
    print(f"lote_devolvido={restore(app)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
