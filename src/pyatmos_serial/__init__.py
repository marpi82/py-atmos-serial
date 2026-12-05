"""ATMOSNET RS485 bus client (passive listen, diagnostics, optional future write)."""

from __future__ import annotations

import logging
from importlib.metadata import PackageNotFoundError, version

from pyatmos_serial.diagnostics import (
    BusStats,
    FrameTrace,
    SessionCompare,
    SessionSnapshot,
    analyze_capture,
    compare_sessions,
    iter_frames,
    load_capture,
    snapshot_session,
    trace_frame,
    trace_frames,
)
from pyatmos_serial.errors import AtmosError, NotOpenError, ProtocolError, ProtocolUnknownError
from pyatmos_serial.feed import AtmosSerialFeed, EventBus, ObservationUpdate, ValueStore
from pyatmos_serial.port import (
    ByteSink,
    ByteSource,
    ReplaySource,
    SerialPortSource,
    SerialSettings,
    UnarmedByteSink,
)
from pyatmos_serial.protocol import (
    ADDR_AC22_ARU30,
    ADDR_AC25_ARU10,
    ADDR_BROADCAST,
    ADDR_C0_REPLY,
    ADDR_DISPLAY,
    ADDR_IDENTIFY_REPLY,
    ADDR_WG1000,
    CODEC_IMPLEMENTED,
    SYNC,
    AtmosnetFrame,
    FrameParser,
    ParseReport,
    decode_frame,
    decode_frames,
    encode_frame,
    half_to_quantity,
    parse_buffer,
    quantity_to_half,
)
from pyatmos_serial.session import AtmosSerialSession
from pyatmos_serial.telemetry import (
    CIRCUIT_DHW,
    CIRCUIT_MAX,
    CIRCUIT_MIN,
    CIRCUIT_OX_MAX,
    CircuitKind,
    CircuitState,
    Observation,
    ObservationBatch,
    PeerInfo,
    PeerInventory,
    Plant,
    PlantSnapshot,
    TelemetryPipeline,
)

logger = logging.getLogger(__name__)
logger.addHandler(logging.NullHandler())

try:
    __version__ = version("py-atmos-serial")
except PackageNotFoundError:
    __version__ = "0.0.0"

__all__ = [
    "ADDR_AC22_ARU30",
    "ADDR_AC25_ARU10",
    "ADDR_BROADCAST",
    "ADDR_C0_REPLY",
    "ADDR_DISPLAY",
    "ADDR_IDENTIFY_REPLY",
    "ADDR_WG1000",
    "CIRCUIT_DHW",
    "CIRCUIT_MAX",
    "CIRCUIT_MIN",
    "CIRCUIT_OX_MAX",
    "CODEC_IMPLEMENTED",
    "SYNC",
    "AtmosError",
    "AtmosSerialFeed",
    "AtmosSerialSession",
    "AtmosnetFrame",
    "BusStats",
    "ByteSink",
    "ByteSource",
    "CircuitKind",
    "CircuitState",
    "EventBus",
    "FrameParser",
    "FrameTrace",
    "NotOpenError",
    "Observation",
    "ObservationBatch",
    "ObservationUpdate",
    "ParseReport",
    "PeerInfo",
    "PeerInventory",
    "Plant",
    "PlantSnapshot",
    "ProtocolError",
    "ProtocolUnknownError",
    "ReplaySource",
    "SerialPortSource",
    "SerialSettings",
    "SessionCompare",
    "SessionSnapshot",
    "TelemetryPipeline",
    "UnarmedByteSink",
    "ValueStore",
    "__version__",
    "analyze_capture",
    "compare_sessions",
    "decode_frame",
    "decode_frames",
    "encode_frame",
    "half_to_quantity",
    "iter_frames",
    "load_capture",
    "parse_buffer",
    "quantity_to_half",
    "snapshot_session",
    "trace_frame",
    "trace_frames",
]
