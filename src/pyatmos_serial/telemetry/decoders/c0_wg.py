"""Decode C0 telemetry pushed to the WG1000 slot (``0B0001``)."""

from __future__ import annotations

import struct
import time
from collections.abc import Sequence

from pyatmos_serial.protocol.constants import ADDR_WG1000, KIND_TYPE1
from pyatmos_serial.protocol.frame import AtmosnetFrame
from pyatmos_serial.protocol.half import half_to_quantity
from pyatmos_serial.telemetry.observation import Observation, ObservationBatch


def decode_c0_wg(frame: AtmosnetFrame, *, now: float | None = None) -> ObservationBatch | None:
    """Decode a type-1 C0 poll addressed to the WG1000 slot.

    Missing WG on the bus simply means this decoder never matches. Other
    topologies are unaffected.

    Args:
        frame: Validated ATMOSNET frame.
        now: Monotonic timestamp for observations.
    """
    if frame.kind != KIND_TYPE1 or frame.address != ADDR_WG1000:
        return None
    payload = frame.payload
    if len(payload) < 6 or not payload.startswith(b"\xc0\x00"):
        return None
    stamp = time.monotonic() if now is None else now
    observations: list[Observation] = []
    offset = 6
    while offset + 2 <= len(payload):
        tag = payload[offset]
        size = payload[offset + 1]
        if size < 2 or offset + size > len(payload):
            break
        data = payload[offset + 2 : offset + size]
        if tag == 2:
            observations.extend(_tag2(data, frame.address, stamp))
        elif tag == 3 and size == 11 and len(data) >= 9:
            observations.extend(_tag3_rtc(data, frame.address, stamp))
        offset += size
    if not observations:
        return None
    return ObservationBatch(
        frame_address=frame.address,
        frame_kind=frame.kind,
        observations=tuple(observations),
    )


def _tag2(data: bytes, address: int, stamp: float) -> Sequence[Observation]:
    if not data:
        return ()
    sub = data[0]
    out: list[Observation] = []
    if sub == 0 and len(data) >= 9:
        af, af_min, af_max = struct.unpack_from("<HHH", data, 3)
        # Wire zero means "missing" on this strip (same rule as room temp/humidity).
        if af:
            out.append(Observation("outdoor_temp", half_to_quantity(af), "°C", source_address=address, ts=stamp))
        if af_min:
            out.append(Observation("outdoor_temp_min", half_to_quantity(af_min), "°C", source_address=address, ts=stamp))
        if af_max:
            out.append(Observation("outdoor_temp_max", half_to_quantity(af_max), "°C", source_address=address, ts=stamp))
        return out
    if 1 <= sub <= 4 and len(data) >= 21:
        temp, humid = struct.unpack_from("<HH", data, 2)
        comfort, reduced = struct.unpack_from("<HH", data, 17)
        if temp:
            out.append(Observation("room_temp", half_to_quantity(temp), "°C", channel=sub, source_address=address, ts=stamp))
        if humid:
            out.append(
                Observation(
                    "room_humidity",
                    half_to_quantity(humid),
                    "%",
                    channel=sub,
                    source_address=address,
                    ts=stamp,
                )
            )
        if comfort:
            out.append(
                Observation(
                    "comfort_setpoint",
                    half_to_quantity(comfort),
                    "°C",
                    channel=sub,
                    source_address=address,
                    ts=stamp,
                )
            )
        if reduced:
            out.append(
                Observation(
                    "reduced_setpoint",
                    half_to_quantity(reduced),
                    "°C",
                    channel=sub,
                    source_address=address,
                    ts=stamp,
                )
            )
        return out
    if sub == 5 and len(data) >= 21:
        # ATMOS channel codes: SF = DHW tank, WF = boiler water (same as display).
        # Evidence for @17 = DHW comfort/SF target (not inferred):
        # - same half offset as room comfort in sub 1..4;
        # - AC22 C0 class-03 slot4 map: sp1 = SF target, sp2 = WF;
        # - fixture ``wg_c0_rooms.bin``: SF≈58.9, @17≈50.0, @19≈45.0 (= WF).
        # @19 remains plant ``boiler_temp`` — never DHW reduced_setpoint.
        sf, _unused = struct.unpack_from("<HH", data, 2)
        comfort, wf = struct.unpack_from("<HH", data, 17)
        if sf:
            out.append(Observation("dhw_temp", half_to_quantity(sf), "°C", source_address=address, ts=stamp))
        if comfort:
            out.append(
                Observation(
                    "comfort_setpoint",
                    half_to_quantity(comfort),
                    "°C",
                    channel=5,
                    source_address=address,
                    ts=stamp,
                    raw_fields={"tag2_sub": 5, "field": "sf_target"},
                )
            )
        if wf:
            out.append(Observation("boiler_temp", half_to_quantity(wf), "°C", source_address=address, ts=stamp))
        return out
    return ()


def _tag3_rtc(data: bytes, address: int, stamp: float) -> Sequence[Observation]:
    flags, hour, minute, second, day, month, year, weekday = struct.unpack_from("<BBBBBBHB", data, 0)
    return (
        Observation(
            "rtc",
            {
                "flags": flags,
                "hour": hour,
                "minute": minute,
                "second": second,
                "day": day,
                "month": month,
                "year": year,
                "weekday": weekday,
            },
            source_address=address,
            ts=stamp,
            raw_fields={"flags": flags},
        ),
    )
