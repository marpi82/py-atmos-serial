"""ATMOSNET wire constants observed on the RS485 bus."""

from __future__ import annotations

SYNC: bytes = b"\xee\xbb"

# Frame kinds in the low nibble of the sequence/type byte.
KIND_TYPE1: int = 0x1
KIND_TYPE2: int = 0x2
KIND_TYPE4: int = 0x4
KIND_TYPE_F: int = 0xF

# Lab peer addresses (class << 16 | unit). Absence on a bus is normal.
ADDR_BROADCAST: int = 0x000000
ADDR_DISPLAY: int = 0x000010
ADDR_AC22_ARU30: int = 0x0308C2
ADDR_AC25_ARU10: int = 0x05041A
ADDR_WG1000: int = 0x0B0001
ADDR_C0_REPLY: int = 0xFFC0FF
ADDR_IDENTIFY_REPLY: int = 0xFF080C

DISPLAY_PREFIX: bytes = b"\x08\x05\x06\x10"

# Observed UART profile for ATMOSNET on RS485-1.
DEFAULT_BAUDRATE: int = 57600
DEFAULT_PARITY: str = "E"
DEFAULT_BYTESIZE: int = 8
DEFAULT_STOPBITS: int = 1
