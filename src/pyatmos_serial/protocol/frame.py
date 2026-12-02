"""ATMOSNET frame encode/decode and stream parser."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from pyatmos_serial.errors import ProtocolError
from pyatmos_serial.protocol.constants import (
    DEFAULT_PARSER_BUFFER_LIMIT,
    KIND_TYPE1,
    KIND_TYPE2,
    KIND_TYPE4,
    KIND_TYPE_F,
    MAX_FRAME_BYTES,
    MAX_PAYLOAD_LEN,
    SYNC,
)
from pyatmos_serial.protocol.crc import header_crc, payload_crc

# True once this module parses captured ATMOSNET traffic.
CODEC_IMPLEMENTED: bool = True


@dataclass(frozen=True)
class AtmosnetFrame:
    """One validated ATMOSNET frame.

    Attributes:
        sequence: High nibble of the type/sequence byte (0-15).
        kind: Low nibble frame type (1, 2, 4, or 0xF).
        address: 24-bit big-endian peer or logical address.
        payload: Body bytes (empty for header-only kinds 4 and F).
        raw: Full on-wire bytes including sync and CRCs, when known.
    """

    sequence: int
    kind: int
    address: int
    payload: bytes
    raw: bytes | None = None


@dataclass(frozen=True)
class ParseReport:
    """Counters from a streaming parse pass.

    Attributes:
        frames: Validated frames.
        discarded_bytes: Bytes skipped while resynchronizing.
        crc_failures: Header or payload CRC mismatches that forced a resync step.
        truncated_tail: Unconsumed bytes left at the end of the buffer.
    """

    frames: tuple[AtmosnetFrame, ...]
    discarded_bytes: int
    crc_failures: int
    truncated_tail: bytes


def expected_frame_size(header: bytes) -> int:
    """Return the full frame length implied by an 8-byte header.

    Args:
        header: At least eight bytes starting with sync.

    Raises:
        ProtocolError: Sync, header CRC, or kind is invalid.
    """
    if len(header) < 8:
        raise ProtocolError("ATMOSNET header is too short")
    if header[:2] != SYNC:
        raise ProtocolError("ATMOSNET sync marker is missing")
    if header_crc(header[2:7]) != header[7]:
        raise ProtocolError("ATMOSNET header CRC mismatch")
    kind = header[2] & 0x0F
    if kind in (KIND_TYPE1, KIND_TYPE2):
        # header[6] is one byte, so size is at most MAX_FRAME_BYTES (266).
        return 11 + header[6]
    if kind in (KIND_TYPE4, KIND_TYPE_F):
        return 8
    raise ProtocolError(f"unsupported ATMOSNET frame kind {kind:#x}")


def decode_frame(raw: bytes) -> AtmosnetFrame:
    """Validate and decode one complete frame.

    Args:
        raw: Full frame bytes including sync and trailing CRC when present.

    Raises:
        ProtocolError: Length, CRC, or kind is invalid.
    """
    size = expected_frame_size(raw)
    if len(raw) != size:
        raise ProtocolError("ATMOSNET frame length mismatch")
    kind = raw[2] & 0x0F
    payload = raw[8:-2] if size > 8 else b""
    if payload and payload_crc(payload) != int.from_bytes(raw[-2:], "big"):
        raise ProtocolError("ATMOSNET payload CRC mismatch")
    return AtmosnetFrame(
        sequence=raw[2] >> 4,
        kind=kind,
        address=int.from_bytes(raw[3:6], "big"),
        payload=payload,
        raw=raw,
    )


def encode_frame(*, sequence: int, kind: int, address: int, payload: bytes = b"") -> bytes:
    """Build on-wire bytes for one ATMOSNET frame.

    Args:
        sequence: 0-15 sequence nibble.
        kind: Frame kind (1, 2, 4, or 0xF).
        address: 24-bit address.
        payload: Body for kinds 1 and 2; must be empty for 4 and F.

    Raises:
        ProtocolError: Arguments are out of range for the kind.
    """
    if not 0 <= sequence <= 0xF:
        raise ProtocolError("sequence nibble out of range")
    if not 0 <= address <= 0xFFFFFF:
        raise ProtocolError("address out of 24-bit range")
    if kind in (KIND_TYPE4, KIND_TYPE_F):
        if payload:
            raise ProtocolError("header-only ATMOSNET kinds cannot carry a payload")
        head = bytes([(sequence << 4) | kind]) + address.to_bytes(3, "big") + bytes([0])
        return SYNC + head + bytes([header_crc(head)])
    if kind not in (KIND_TYPE1, KIND_TYPE2):
        raise ProtocolError(f"unsupported ATMOSNET frame kind {kind:#x}")
    if len(payload) > MAX_PAYLOAD_LEN:
        raise ProtocolError("ATMOSNET payload is too long")
    if not payload:
        raise ProtocolError("type 1/2 frames need a payload")
    # Wire length field is len(payload) - 1 for type 1/2 (matches lab captures).
    # MAX_PAYLOAD_LEN keeps this within one byte.
    length_field = len(payload) - 1
    head = bytes([(sequence << 4) | kind]) + address.to_bytes(3, "big") + bytes([length_field])
    body = SYNC + head + bytes([header_crc(head)]) + payload + payload_crc(payload).to_bytes(2, "big")
    return body


class FrameParser:
    """Stateful ATMOSNET stream parser.

    Retains a partial frame across feeds. Corrupt bytes are discarded during
    resynchronization. Missing peers or empty traffic are not errors. The
    internal buffer is capped so a stuck resync cannot grow without bound.
    """

    def __init__(self, *, max_buffer_bytes: int = DEFAULT_PARSER_BUFFER_LIMIT) -> None:
        """Start with an empty buffer and zero counters.

        Args:
            max_buffer_bytes: Soft cap on buffered bytes; excess input is dropped
                from the front after counting it as discarded.
        """
        if max_buffer_bytes < MAX_FRAME_BYTES:
            raise ProtocolError("parser buffer limit must fit at least one ATMOSNET frame")
        self._buffer = bytearray()
        self._max_buffer_bytes = max_buffer_bytes
        self.discarded_bytes = 0
        self.crc_failures = 0

    def reset(self) -> None:
        """Clear the buffer and counters when the stream changes."""
        self._buffer.clear()
        self.discarded_bytes = 0
        self.crc_failures = 0

    def feed(self, data: bytes) -> tuple[AtmosnetFrame, ...]:
        """Consume ``data`` and return newly completed frames.

        Args:
            data: Next chunk from the byte source.
        """
        if data:
            self._buffer.extend(data)
            overflow = len(self._buffer) - self._max_buffer_bytes
            if overflow > 0:
                del self._buffer[:overflow]
                self.discarded_bytes += overflow
        return self._drain()

    def finish(self) -> ParseReport:
        """Flush remaining bytes at end-of-stream and return a report."""
        frames = self._drain()
        truncated = bytes(self._buffer)
        self._buffer.clear()
        return ParseReport(
            frames=frames,
            discarded_bytes=self.discarded_bytes,
            crc_failures=self.crc_failures,
            truncated_tail=truncated,
        )

    def _drain(self) -> tuple[AtmosnetFrame, ...]:
        out: list[AtmosnetFrame] = []
        while True:
            start = self._buffer.find(SYNC)
            if start < 0:
                if self._buffer:
                    # Keep a trailing 0xEE that might become sync.
                    if self._buffer[-1] == SYNC[0]:
                        self.discarded_bytes += len(self._buffer) - 1
                        self._buffer[:] = self._buffer[-1:]
                    else:
                        self.discarded_bytes += len(self._buffer)
                        self._buffer.clear()
                break
            if start > 0:
                self.discarded_bytes += start
                del self._buffer[:start]
            if len(self._buffer) < 8:
                break
            header = bytes(self._buffer[:8])
            if header_crc(header[2:7]) != header[7]:
                self.crc_failures += 1
                self.discarded_bytes += 1
                del self._buffer[0]
                continue
            try:
                size = expected_frame_size(header)
            except ProtocolError:
                # Sync/kind problems after a valid CRC are not checksum failures.
                self.discarded_bytes += 1
                del self._buffer[0]
                continue
            if len(self._buffer) < size:
                break
            raw = bytes(self._buffer[:size])
            try:
                frame = decode_frame(raw)
            except ProtocolError:
                self.crc_failures += 1
                self.discarded_bytes += 1
                del self._buffer[0]
                continue
            del self._buffer[:size]
            out.append(frame)
        return tuple(out)


def parse_buffer(data: bytes) -> ParseReport:
    """Parse a complete buffer (capture file) and return frames plus stats.

    Large captures are fed in bounded chunks so the stream parser never trims
    away the start of a valid dump under :data:`DEFAULT_PARSER_BUFFER_LIMIT`.

    Args:
        data: Entire capture or chunk.
    """
    parser = FrameParser()
    # Keep headroom for one max-sized partial frame between chunks.
    step = DEFAULT_PARSER_BUFFER_LIMIT - MAX_FRAME_BYTES
    frames: list[AtmosnetFrame] = []
    for offset in range(0, len(data), step):
        frames.extend(parser.feed(data[offset : offset + step]))
    report = parser.finish()
    return ParseReport(
        frames=tuple(frames) + report.frames,
        discarded_bytes=report.discarded_bytes,
        crc_failures=report.crc_failures,
        truncated_tail=report.truncated_tail,
    )


def iter_raw_frames(data: bytes) -> Iterator[AtmosnetFrame]:
    """Yield validated frames from ``data``.

    Args:
        data: Byte stream or capture contents.
    """
    yield from parse_buffer(data).frames


def decode_frames(buffer: bytes) -> tuple[tuple[AtmosnetFrame, ...], bytes]:
    """Split ``buffer`` into frames and the unconsumed tail.

    Args:
        buffer: Bytes read since the previous call.

    Returns:
        Validated frames and any truncated trailing bytes.
    """
    if not buffer:
        return (), b""
    report = parse_buffer(buffer)
    return report.frames, report.truncated_tail
