"""ATMOSNET CRC helpers."""

from __future__ import annotations

import binascii

_HEADER_POLY = 0x2F
_HEADER_INIT = 0xFF


def header_crc(data: bytes) -> int:
    """Return the CRC-8 covering the five header bytes after sync.

    Args:
        data: Exactly the sequence/type byte through the length byte.

    Returns:
        CRC-8 with polynomial ``0x2F`` and init ``0xFF``.
    """
    crc = _HEADER_INIT
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ (_HEADER_POLY if crc & 0x80 else 0)) & 0xFF
    return crc


def payload_crc(payload: bytes) -> int:
    """Return CRC-16/XMODEM over ``payload``.

    Args:
        payload: Frame body between the header CRC and the trailing CRC16.

    Returns:
        Big-endian CRC-16/XMODEM value.
    """
    return binascii.crc_hqx(payload, 0)
