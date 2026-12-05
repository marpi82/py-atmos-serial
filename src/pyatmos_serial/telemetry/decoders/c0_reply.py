"""Decode short type-2 replies on the shared ``FFC0FF`` address."""

from __future__ import annotations

import time

from pyatmos_serial.protocol.constants import ADDR_C0_REPLY, KIND_TYPE2
from pyatmos_serial.protocol.frame import AtmosnetFrame
from pyatmos_serial.protocol.half import half_to_quantity
from pyatmos_serial.telemetry.observation import Observation, ObservationBatch


def decode_c0_reply(frame: AtmosnetFrame, *, now: float | None = None) -> ObservationBatch | None:
    """Decode compact peer replies observed on ``FFC0FF``.

    Lab-inferred channel stamps (not a decoded ACD Ox index):
    - ``00 0B …`` with BE16 temp/humidity → channel 1 (AC25 / ARU10 shape)
    - ``02 03 …`` with LE16 temp/humidity → channel 2 (AC22 / ARU30 shape)

    Observations set ``raw_fields["ox_inferred"] = True`` so
    :class:`~pyatmos_serial.telemetry.plant.Plant` skips them for circuit
    reduction until a verified peer→Ox binding exists. ``ValueStore`` still
    keeps the diagnostic channel.

    Wire zero means missing (same rule as the C0→WG path). A lone ACK ``00``
    without measurements returns ``None``.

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
        return _room_batch(
            frame,
            stamp=stamp,
            channel=1,
            temp=temp,
            humid=humid,
            reply="ac25_short",
        )
    if len(payload) >= 6 and payload[:2] == b"\x02\x03":
        temp = int.from_bytes(payload[2:4], "little")
        humid = int.from_bytes(payload[4:6], "little")
        return _room_batch(
            frame,
            stamp=stamp,
            channel=2,
            temp=temp,
            humid=humid,
            reply="ac22_short",
        )
    return None


def _room_batch(
    frame: AtmosnetFrame,
    *,
    stamp: float,
    channel: int,
    temp: int,
    humid: int,
    reply: str,
) -> ObservationBatch | None:
    observations: list[Observation] = []
    # channel is a lab heuristic from reply shape; not a verified Ox index.
    raw = {"reply": reply, "ox_inferred": True}
    if temp:
        observations.append(
            Observation(
                "room_temp",
                half_to_quantity(temp),
                "°C",
                channel=channel,
                source_address=frame.address,
                ts=stamp,
                raw_fields=raw,
            )
        )
    if humid:
        observations.append(
            Observation(
                "room_humidity",
                half_to_quantity(humid),
                "%",
                channel=channel,
                source_address=frame.address,
                ts=stamp,
                raw_fields=raw,
            )
        )
    if not observations:
        return None
    return ObservationBatch(
        frame_address=frame.address,
        frame_kind=frame.kind,
        observations=tuple(observations),
    )
