"""Strict Decimal input handling and deterministic currency allocation."""
from decimal import Decimal, InvalidOperation, ROUND_DOWN, ROUND_HALF_UP

from fastapi import HTTPException

CENT = Decimal("0.01")
ZERO = Decimal("0")


def number(value, label, *, positive=False, default=None, signed=False):
    """Return a finite Decimal, rejecting booleans, containers and NaN/Infinity."""
    if value is None and default is not None:
        value = default
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise HTTPException(400, f"{label} must be a number.")
    if isinstance(value, str):
        value = value.strip()
        if not value:
            raise HTTPException(400, f"{label} must be a number.")
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise HTTPException(400, f"{label} must be a number.")
    if not result.is_finite():
        raise HTTPException(400, f"{label} must be finite.")
    if positive and result <= 0:
        raise HTTPException(400, f"{label} must be positive.")
    if not positive and not signed and result < 0:
        raise HTTPException(400, f"{label} must be non-negative.")
    return result


def money(value):
    """Quantize a Decimal-compatible value using normal currency rounding."""
    if not isinstance(value, Decimal):
        value = Decimal(str(value))
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def db_number(value):
    """SQLite's REAL storage boundary; all calculations before this use Decimal."""
    return float(value)


def allocate(total, weights):
    """Allocate a non-negative currency amount exactly across Decimal weights.

    Largest-remainder rounding keeps the allocated sum equal to ``total`` and
    makes the result deterministic when several lines have equal remainders.
    """
    total = money(total)
    if total < 0:
        raise ValueError("Only non-negative amounts can be allocated")
    if not weights:
        return []
    weight_sum = sum(weights, ZERO)
    if total == 0:
        return [money(0) for _ in weights]
    if weight_sum <= 0 or any(w < 0 for w in weights):
        raise ValueError("Allocation weights must be non-negative and non-zero")
    raw = [total * weight / weight_sum for weight in weights]
    base = [value.quantize(CENT, rounding=ROUND_DOWN) for value in raw]
    cents_left = int((total - sum(base, ZERO)) / CENT)
    order = sorted(range(len(weights)),
                   key=lambda i: (raw[i] - base[i], -i), reverse=True)
    for i in order[:cents_left]:
        base[i] += CENT
    return base
