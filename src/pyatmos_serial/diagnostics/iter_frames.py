"""Offline helpers over capture files and byte buffers."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from pyatmos_serial.diagnostics.stats import BusStats
from pyatmos_serial.diagnostics.trace import FrameTrace, trace_frames
from pyatmos_serial.errors import ProtocolError
from pyatmos_serial.protocol.constants import DEFAULT_CAPTURE_MAX_BYTES
from pyatmos_serial.protocol.frame import AtmosnetFrame, ParseReport, parse_buffer
from pyatmos_serial.telemetry.pipeline import TelemetryPipeline


def load_capture(path: str | Path, *, max_bytes: int = DEFAULT_CAPTURE_MAX_BYTES) -> bytes:
    """Read a raw capture file.

    Args:
        path: Path to a ``.bin`` (or any binary) capture.
        max_bytes: Refuse files larger than this many bytes (defense in depth
            for the local diagnostics CLI).

    Raises:
        ProtocolError: The file exceeds ``max_bytes``.
    """
    target = Path(path)
    size = target.stat().st_size
    if size > max_bytes:
        raise ProtocolError(f"capture exceeds max_bytes ({size} > {max_bytes})")
    return target.read_bytes()


def iter_frames(
    data: bytes | str | Path,
    *,
    max_bytes: int = DEFAULT_CAPTURE_MAX_BYTES,
) -> Iterator[AtmosnetFrame]:
    """Yield validated frames from bytes or a capture path.

    Args:
        data: Raw bytes, or a filesystem path to a capture.
        max_bytes: Size cap when ``data`` is a filesystem path.
    """
    raw = data if isinstance(data, bytes) else load_capture(data, max_bytes=max_bytes)
    yield from parse_buffer(raw).frames


def analyze_capture(
    data: bytes | str | Path,
    *,
    decode: bool = True,
    max_bytes: int = DEFAULT_CAPTURE_MAX_BYTES,
) -> tuple[ParseReport, BusStats, list[FrameTrace], TelemetryPipeline]:
    """Parse a capture and optionally decode telemetry.

    Args:
        data: Raw bytes or capture path.
        decode: When true, run the default telemetry pipeline for traces.
        max_bytes: Size cap when ``data`` is a filesystem path.
    """
    raw = data if isinstance(data, bytes) else load_capture(data, max_bytes=max_bytes)
    report = parse_buffer(raw)
    stats = BusStats()
    stats.note_report(report)
    pipeline = TelemetryPipeline()
    traces = trace_frames(report.frames, pipeline=pipeline if decode else None)
    return report, stats, traces, pipeline
