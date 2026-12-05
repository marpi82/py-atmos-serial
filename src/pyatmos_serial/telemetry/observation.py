"""Semantic observations decoded from ATMOSNET payloads."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Observation:
    """One engineering value with a stable semantic key.

    Protocol offsets and WG1000 register numbers are not observation ids.

    Attributes:
        key: Stable name such as ``outdoor_temp`` or ``room_temp``.
        value: Engineering value. Most keys use a scalar (``float``, ``int``,
            ``bool``, ``str``). The ``rtc`` key is the exception: its value is a
            small ``dict`` of calendar fields from the C0 tag3 block.
        unit: Unit string when applicable (``°C``, ``%``, …).
        channel: Optional index when the key is channel-scoped. For homepage
            climate keys: ACD ``O1…O4`` (``1…4``) or DHW setpoints (``5``).
            Display may also stamp other keys (e.g. ``flow_temp`` VF1/VF2).
        source_address: 24-bit wire address of the frame that produced this.
        ts: Monotonic receive timestamp.
        raw_fields: Optional decoder-specific extras for diagnostics.
    """

    key: str
    value: Any
    unit: str | None = None
    channel: int | None = None
    source_address: int | None = None
    ts: float = field(default_factory=time.monotonic)
    raw_fields: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ObservationBatch:
    """Observations produced from one decoded frame.

    Attributes:
        frame_address: Address of the source frame.
        frame_kind: ATMOSNET kind.
        observations: Zero or more decoded values.
        unknown: True when no decoder claimed the payload.
    """

    frame_address: int
    frame_kind: int
    observations: tuple[Observation, ...]
    unknown: bool = False
