"""Decode display / info pages addressed to logical ``000010``.

Caption ids and on/off text references observed on AC16D PRG 2.0x (and shared
with community decode work) map to semantic :class:`Observation` keys. Values
stay in engineering units here; Home Assistant does not receive tenths or raw
caption ids as the public observation identity.
"""

from __future__ import annotations

import re
import struct
import time
from collections.abc import Sequence

from pyatmos_serial.protocol.constants import ADDR_DISPLAY, DISPLAY_PREFIX, KIND_TYPE1
from pyatmos_serial.protocol.frame import AtmosnetFrame
from pyatmos_serial.telemetry.observation import Observation, ObservationBatch

_RECORD_HEADER = struct.Struct("<BBBHHHB")
_TEMPERATURE = re.compile(r"\s*([+-]?\d+(?:[,.]\d+)?)\s*(?:°C)?\s*")
_NUMBER = re.compile(r"-?\d+(?:[,.]\d+)?")

_TXT_OFF = 2007
_TXT_ON = 2008

# Caption id (record title) → (observation key, "/" field index, unit).
# Field index 1 is used when the line is ``current / setpoint``.
_NUMERIC_CAPTIONS: dict[int, tuple[str, int, str]] = {
    1014: ("outdoor_temp", 0, "°C"),
    1016: ("flue_temp", 0, "°C"),
    1035: ("buffer_bottom_temp", 0, "°C"),
    1041: ("solar_return_temp", 0, "°C"),
    1042: ("solar_tank_temp", 0, "°C"),
    1043: ("solar_collector_temp", 0, "°C"),
    1052: ("buffer_temp", 0, "°C"),
    1080: ("dhw_temp", 0, "°C"),
    1087: ("flow_temp", 0, "°C"),
    1091: ("boiler_temp", 0, "°C"),
    1092: ("boiler_return_temp", 0, "°C"),
    1183: ("outdoor_temp_avg", 1, "°C"),
    1270: ("burner_hours", 0, "h"),
    1283: ("room_setpoint", 1, "°C"),
    1313: ("mixer_position", 0, "%"),
    1321: ("flow_setpoint", 1, "°C"),
}

# Caption id → observation key for FF text-reference on/off lines.
_ONOFF_CAPTIONS: dict[int, str] = {
    1205: "boiler_pump",
    1260: "burner",
    1266: "flue_fan",
    1297: "circuit_pump",
    1346: "solar_pump",
}

_CHANNELS = dict(
    zip(
        range(0x0627, 0x0633),
        ("AF", "WF", "SF", "VF1", "VF2", "AGF", "PF", "VI1", "VI2", "VI3", "VI4", "VI5"),
        strict=True,
    )
)
# ATMOS channel codes: WF = boiler water, SF = DHW tank (matches captions 1091/1080).
_KEY_FOR_CHANNEL: dict[str, tuple[str, int | None]] = {
    "AF": ("outdoor_temp", None),
    "WF": ("boiler_temp", None),
    "SF": ("dhw_temp", None),
    "VF1": ("flow_temp", 1),
    "VF2": ("flow_temp", 2),
    "AGF": ("flue_temp", None),
    "PF": ("buffer_temp", None),
    "VI1": ("aux_temp_1", None),
    "VI2": ("aux_temp_2", None),
    "VI3": ("aux_temp_3", None),
    "VI4": ("aux_temp_4", None),
    "VI5": ("aux_temp_5", None),
}


def decode_display(frame: AtmosnetFrame, *, now: float | None = None) -> ObservationBatch | None:
    """Decode captioned display / info lines when the frame targets ``000010``.

    Args:
        frame: Validated ATMOSNET frame.
        now: Monotonic timestamp.
    """
    if frame.kind != KIND_TYPE1 or frame.address != ADDR_DISPLAY:
        return None
    payload = frame.payload
    if not payload.startswith(DISPLAY_PREFIX) or len(payload) < 6:
        return None
    stamp = time.monotonic() if now is None else now
    try:
        records = _display_records(payload)
    except ValueError:
        return None
    observations: list[Observation] = []
    for record in records:
        observations.extend(_record_observations(record, frame.address, stamp))
    return ObservationBatch(
        frame_address=frame.address,
        frame_kind=frame.kind,
        observations=tuple(observations),
        unknown=False,
    )


def decode_display_payloads(
    payloads: Sequence[bytes],
    *,
    source_address: int = ADDR_DISPLAY,
    now: float | None = None,
) -> tuple[Observation, ...]:
    """Decode captioned lines from consecutive display page payloads.

    Each page starts with the display envelope (prefix + cursor). This helper
    strips those envelopes, concatenates the record regions, and scans for
    captioned lines so a record split across two transport frames still
    decodes.

    Args:
        payloads: Raw payload bodies (without wire header / CRC).
        source_address: Address stamped on each observation.
        now: Monotonic timestamp.
    """
    stamp = time.monotonic() if now is None else now
    stream = assemble_display_record_stream(payloads)
    observations: list[Observation] = []
    for body, caption, first, second, group in _scan_caption_lines(stream):
        observations.extend(
            _line_observations(
                body,
                caption=caption,
                first=first,
                second=second,
                group=group,
                address=source_address,
                stamp=stamp,
            )
        )
    return tuple(observations)


def assemble_display_record_stream(payloads: Sequence[bytes]) -> bytes:
    """Strip page envelopes and concatenate record regions.

    Args:
        payloads: Display page payloads including prefix and cursor.
    """
    out = bytearray()
    for payload in payloads:
        out.extend(_record_region(payload))
    return bytes(out)


def _record_region(payload: bytes) -> bytes:
    """Return the bytes after the display page envelope, or empty."""
    if not payload.startswith(DISPLAY_PREFIX) or len(payload) < 6:
        return b""
    cursor = int.from_bytes(payload[4:6], "little") & 0x7FFF
    offset = 6 if cursor else 11
    if len(payload) < offset:
        return b""
    return payload[offset:]


def _display_records(payload: bytes) -> list[dict[str, object]]:
    region = _record_region(payload)
    if not region and len(payload) >= 6:
        # Envelope present but no room for the record region yet.
        cursor = int.from_bytes(payload[4:6], "little") & 0x7FFF
        offset = 6 if cursor else 11
        if len(payload) < offset:
            raise ValueError("truncated display page")
    return _parse_records(region)


def _parse_records(blob: bytes) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    offset = 0
    while offset < len(blob):
        if len(blob) - offset < _RECORD_HEADER.size + 1:
            # Incomplete trailing bytes: page may continue in the next frame.
            break
        style, option, group, first, second, title, size = _RECORD_HEADER.unpack_from(blob, offset)
        start = offset + _RECORD_HEADER.size
        end = start + size
        if end >= len(blob):
            break
        if blob[end] != 0:
            raise ValueError("invalid display text terminator")
        body = blob[start:end]
        records.append(
            {
                "style": style,
                "option": option,
                "group": group,
                "first": first,
                "second": second,
                "title": title,
                "body": body,
            }
        )
        offset = end + 1
    return records


def _scan_caption_lines(
    blob: bytes,
) -> list[tuple[bytes, int, int, int, int]]:
    """Sliding scan for captioned lines across a record-region stream."""
    out: list[tuple[bytes, int, int, int, int]] = []
    i = 0
    limit = len(blob) - 11
    while i < limit:
        typ, group = blob[i], blob[i + 2]
        if typ > 3 or group >= 0x40:
            i += 1
            continue
        first = blob[i + 3] | blob[i + 4] << 8
        second = blob[i + 5] | blob[i + 6] << 8
        caption = blob[i + 7] | blob[i + 8] << 8
        size = blob[i + 9] + 1
        if i + 10 + size > len(blob):
            # False-positive header or a genuine incomplete tail: keep scanning.
            i += 1
            continue
        value = blob[i + 10 : i + 10 + size]
        body = value[:-1]
        is_ref = len(body) == 3 and body[0] == 0xFF
        is_text = all(0x20 <= c < 0x7F for c in body)
        in_range = (0x300 < first < 0x900 or first == 1614) and 0x300 < caption < 0x900
        if not (1 < size < 40 and value[-1] == 0 and in_range and (is_text or is_ref)):
            i += 1
            continue
        out.append((body, caption, first, second, group))
        i += 10 + size
    return out


def _record_observations(record: dict[str, object], address: int, stamp: float) -> Sequence[Observation]:
    body = record.get("body")
    title = record.get("title")
    first = record.get("first")
    second = record.get("second")
    group = record.get("group")
    if not isinstance(body, (bytes, bytearray)) or not isinstance(title, int):
        return ()
    return _line_observations(
        bytes(body),
        caption=title,
        first=int(first) if isinstance(first, int) else 0,
        second=int(second) if isinstance(second, int) else 0,
        group=int(group) if isinstance(group, int) else 0,
        address=address,
        stamp=stamp,
    )


def _line_observations(
    body: bytes,
    *,
    caption: int,
    first: int,
    second: int,
    group: int,
    address: int,
    stamp: float,
) -> Sequence[Observation]:
    raw = {"caption_id": caption, "group": group, "first": first, "second": second}
    if len(body) == 3 and body[0] == 0xFF:
        key = _ONOFF_CAPTIONS.get(caption)
        if key is None:
            return ()
        ref = body[1] | body[2] << 8
        if ref not in (_TXT_OFF, _TXT_ON):
            return ()
        channel = 1 if key == "circuit_pump" else None
        return (
            Observation(
                key,
                ref == _TXT_ON,
                None,
                channel=channel,
                source_address=address,
                ts=stamp,
                raw_fields={**raw, "text_ref": ref},
            ),
        )

    text = body.decode("latin-1").replace("\x60C", "°C")
    mapped = _NUMERIC_CAPTIONS.get(caption)
    if mapped is not None:
        key, field, unit = mapped
        number = _number_in_field(text, field)
        if number is None:
            return ()
        channel = 1 if key in {"flow_temp", "room_setpoint", "flow_setpoint", "mixer_position"} else None
        return (
            Observation(
                key,
                number,
                unit,
                channel=channel,
                source_address=address,
                ts=stamp,
                raw_fields=raw,
            ),
        )

    # Fallback: pin / function codes AF…VI5 when the caption table has no entry.
    channel_name = _CHANNELS.get(first) or _CHANNELS.get(second)
    if channel_name is None or "°C" not in text:
        return ()
    parts = [_TEMPERATURE.fullmatch(part.strip()) for part in text.split("/")]
    if not parts or not all(parts):
        return ()
    values = [float(part.group(1).replace(",", ".")) for part in parts if part is not None]
    if len(values) != 1:
        return ()
    key, channel = _KEY_FOR_CHANNEL[channel_name]
    return (
        Observation(
            key,
            values[0],
            "°C",
            channel=channel,
            source_address=address,
            ts=stamp,
            raw_fields={**raw, "display_channel": channel_name},
        ),
    )


def _number_in_field(text: str, field: int) -> float | None:
    # Always split on "/" so a missing current reading (``--- / 21,0``) does not
    # fall through to the setpoint when ``field == 0``.
    parts = [part.strip() for part in text.split("/")]
    if field >= len(parts):
        return None
    match = _NUMBER.search(parts[field])
    if match is None:
        return None
    return float(match.group().replace(",", "."))
