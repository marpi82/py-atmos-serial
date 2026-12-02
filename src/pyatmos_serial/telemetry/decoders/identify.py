"""Decode device-identify replies (boot ``08 0B 01``)."""

from __future__ import annotations

import time

from pyatmos_serial.protocol.constants import ADDR_IDENTIFY_REPLY, KIND_TYPE2
from pyatmos_serial.protocol.frame import AtmosnetFrame
from pyatmos_serial.telemetry.observation import Observation, ObservationBatch


def decode_identify(frame: AtmosnetFrame, *, now: float | None = None) -> ObservationBatch | None:
    """Decode an identify reply on ``FF080C``.

    The reply body starts with status bytes followed by an ASCII product string.
    The originating peer address is not in this frame; callers that correlate
    request/response can attach it via :class:`~pyatmos_serial.telemetry.peers.PeerInventory`.

    Args:
        frame: Validated ATMOSNET frame.
        now: Monotonic timestamp.
    """
    if frame.kind != KIND_TYPE2 or frame.address != ADDR_IDENTIFY_REPLY:
        return None
    payload = frame.payload
    if len(payload) < 4 or payload[0] != 0x01:
        return None
    # Live replies: status, ok, optional length byte, then ASCII product string.
    body = payload[2:]
    if body and body[0] < 32 and len(body) > 1:
        body = body[1:]
    text = body.split(b"\x00", 1)[0].decode("ascii", errors="ignore").strip()
    if not text:
        return None
    stamp = time.monotonic() if now is None else now
    return ObservationBatch(
        frame_address=frame.address,
        frame_kind=frame.kind,
        observations=(
            Observation(
                "device_identify",
                text,
                source_address=frame.address,
                ts=stamp,
                raw_fields={"status": payload[0], "ok": payload[1] if len(payload) > 1 else None},
            ),
        ),
    )
