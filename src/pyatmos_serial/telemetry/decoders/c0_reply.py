"""Decode short type-2 replies on the shared ``FFC0FF`` address."""

from __future__ import annotations

import time

from pyatmos_serial.protocol.constants import ADDR_C0_REPLY, KIND_TYPE2
from pyatmos_serial.protocol.frame import AtmosnetFrame
from pyatmos_serial.protocol.half import half_to_quantity
from pyatmos_serial.telemetry.observation import Observation, ObservationBatch


def decode_c0_reply(frame: AtmosnetFrame, *, now: float | None = None) -> ObservationBatch | None:
    """Decode compact peer replies observed on ``FFC0FF``.

    Lab mapping:
    - ``00 0B …`` with BE16 temp/humidity → room channel 1 (AC25 / ARU10 path)
    - ``02 03 …`` with LE16 temp/humidity → room channel 2 (AC22 / ARU30 path)

    A lone ACK ``00`` without measurements returns ``None``.

    Args:
        frame: Validated ATMOSNET frame.
        now: Monotonic timestamp.
    """
    if frame.kind != KIND_TYPE2 or frame.address != ADDR_C0_REPLY:
        return None
    payload = frame.payload
    stamp = time.monotonic() if now is None else now
    if len(payload) >= 8 and payload[:2] == b"\x00\x0b":
        temp = int.from_bytes(payload[4:6], "big")
        humid = int.from_bytes(payload[6:8], "big")
        return ObservationBatch(
            frame_address=frame.address,
            frame_kind=frame.kind,
            observations=(
                Observation(
                    "room_temp",
                    half_to_quantity(temp),
                    "°C",
                    channel=1,
                    source_address=frame.address,
                    ts=stamp,
                    raw_fields={"reply": "ac25_short"},
                ),
                Observation(
                    "room_humidity",
                    half_to_quantity(humid),
                    "%",
                    channel=1,
                    source_address=frame.address,
                    ts=stamp,
                    raw_fields={"reply": "ac25_short"},
                ),
            ),
        )
    if len(payload) >= 6 and payload[:2] == b"\x02\x03":
        temp = int.from_bytes(payload[2:4], "little")
        humid = int.from_bytes(payload[4:6], "little")
        return ObservationBatch(
            frame_address=frame.address,
            frame_kind=frame.kind,
            observations=(
                Observation(
                    "room_temp",
                    half_to_quantity(temp),
                    "°C",
                    channel=2,
                    source_address=frame.address,
                    ts=stamp,
                    raw_fields={"reply": "ac22_short"},
                ),
                Observation(
                    "room_humidity",
                    half_to_quantity(humid),
                    "%",
                    channel=2,
                    source_address=frame.address,
                    ts=stamp,
                    raw_fields={"reply": "ac22_short"},
                ),
            ),
        )
    return None
