import json

from scripts.ops.preencher_premios import fill_metadata, prize_tiers

VALUES = [(1, 0, 0.0), (2, 159, 1815.85), (3, 5732, 35.0), (4, 76882, 14.0), (5, 416831, 7.0)]


def _contest(values: list[tuple[int, int, float]]) -> dict:
    return {
        "premiacoes": [
            {"descricao": f"{16 - tier} acertos", "faixa": tier, "ganhadores": winners, "valorPremio": value}
            for tier, winners, value in values
        ]
    }


def test_incomplete_prizes_are_refused() -> None:
    assert len(prize_tiers(_contest(VALUES)) or []) == 5
    assert prize_tiers(_contest(VALUES[1:])) is None
    assert prize_tiers(_contest([*VALUES[:4], (5, 416831, 0.0)])) is None
    assert prize_tiers({}) is None


def test_only_missing_prizes_are_written_and_the_rest_is_kept() -> None:
    tiers = prize_tiers(_contest(VALUES))
    filled = fill_metadata('{"source": "teste\\u0000"}', tiers)
    assert json.loads(filled) == {"source": "teste\0", "listaRateioPremio": tiers}
    assert fill_metadata(filled, []) is None
