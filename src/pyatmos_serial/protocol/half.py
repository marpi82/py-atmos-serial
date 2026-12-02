"""ATMOS / WG1000 half-scale quantities (°C and %RH)."""

from __future__ import annotations


def half_to_quantity(raw: int) -> float:
    """Convert a 16-bit ATMOS half word to °C or %RH.

    The scale matches HOD16 on the WG1000:
    ``round(raw * 10 / 64) / 10 - 64``.

    Args:
        raw: Unsigned 16-bit wire value.

    Returns:
        Engineering value in degrees Celsius or percent relative humidity.
    """
    return round((raw & 0xFFFF) * 10 / 64) / 10 - 64


def quantity_to_half(value: float) -> int:
    """Encode °C or %RH as an ATMOS half word.

    Args:
        value: Engineering value.

    Returns:
        Unsigned 16-bit wire value.
    """
    return round((value + 64) * 64) & 0xFFFF
