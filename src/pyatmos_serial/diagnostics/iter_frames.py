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
    """Read a capture file as on-wire bytes.

    Plain ``.bin`` dumps are returned as-is. ASCII hex captures (one frame per
    line, ``#`` comments allowed — as in community fixtures) are decoded to
    binary first.

    Args:
        path: Path to a ``.bin``, ``.hex``, or other capture file.
        max_bytes: Refuse files larger than this many bytes (defense in depth
            for the local diagnostics CLI).

    Raises:
        ProtocolError: The file exceeds ``max_bytes``, or a hex capture has no
            frame lines.
    """
    target = Path(path)
    size = target.stat().st_size
    if size > max_bytes:
        raise ProtocolError(f"capture exceeds max_bytes ({size} > {max_bytes})")
    raw = target.read_bytes()
    if target.suffix.lower() == ".hex" or _looks_like_hex_text(raw):
        return _decode_hex_capture(raw)
    return raw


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


def _looks_like_hex_text(raw: bytes) -> bool:
    if not raw or b"\x00" in raw[:512]:
        return False
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError:
        return False
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        compact = "".join(stripped.split())
        if len(compact) >= 16 and all(char in "0123456789abcdefABCDEF" for char in compact):
            return True
    return False


def _decode_hex_capture(raw: bytes) -> bytes:
    out = bytearray()
    for line in raw.decode("ascii").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        try:
            out.extend(bytes.fromhex(stripped))
        except ValueError as exc:
            raise ProtocolError(f"invalid hex capture line: {stripped[:32]!r}") from exc
    if not out:
        raise ProtocolError("hex capture contains no frame lines")
    return bytes(out)
