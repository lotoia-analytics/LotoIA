from __future__ import annotations

_CNPJ_WEIGHTS = (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)


def _check_digit(digits: str, weights: tuple[int, ...] | range) -> str:
    remainder = sum(int(digit) * weight for digit, weight in zip(digits, weights, strict=True)) % 11
    return str(0 if remainder < 2 else 11 - remainder)


def is_valid_cpf_cnpj(digits: str) -> bool:
    """Confere os dígitos verificadores de um CPF (11) ou CNPJ (14), só com números."""
    if not digits.isdigit() or len(set(digits)) == 1:
        return False
    if len(digits) == 11:
        first = _check_digit(digits[:9], range(10, 1, -1))
        return digits[9:] == first + _check_digit(digits[:9] + first, range(11, 1, -1))
    if len(digits) == 14:
        first = _check_digit(digits[:12], _CNPJ_WEIGHTS[1:])
        return digits[12:] == first + _check_digit(digits[:12] + first, _CNPJ_WEIGHTS)
    return False
