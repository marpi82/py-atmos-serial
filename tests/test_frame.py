"""ATMOSNET framing round-trips and stream recovery."""

from __future__ import annotations

from pathlib import Path

import pytest

from pyatmos_serial.errors import ProtocolError
from pyatmos_serial.protocol.constants import ADDR_WG1000, KIND_TYPE1, SYNC
from pyatmos_serial.protocol.frame import (
    CODEC_IMPLEMENTED,
    FrameParser,
    decode_frame,
    encode_frame,
    parse_buffer,
)
from pyatmos_serial.protocol.half import half_to_quantity, quantity_to_half

FIXTURES = Path(__file__).parent / "fixtures"


def test_codec_is_implemented() -> None:
    """Callers can branch on the codec flag."""
    assert CODEC_IMPLEMENTED is True


def test_encode_decode_round_trip() -> None:
    """Header and payload CRCs survive encode → decode."""
    raw = encode_frame(sequence=3, kind=KIND_TYPE1, address=ADDR_WG1000, payload=b"\xc0\x00\x01\x02")
    frame = decode_frame(raw)
    assert frame.sequence == 3
    assert frame.kind == KIND_TYPE1
    assert frame.address == ADDR_WG1000
    assert frame.payload == b"\xc0\x00\x01\x02"
    assert frame.raw == raw
    assert raw.startswith(SYNC)


def test_half_quantity_round_trip() -> None:
    """ATMOS half-scale matches the lab / HOD16 formula."""
    assert half_to_quantity(0x1457) == pytest.approx(17.4)
    assert half_to_quantity(quantity_to_half(21.0)) == pytest.approx(21.0)


def test_parser_resyncs_after_noise() -> None:
    """Garbage before sync is discarded; a later frame still parses."""
    good = encode_frame(sequence=1, kind=KIND_TYPE1, address=0x10, payload=b"\x08\x05\x06\x10\x00\x00")
    parser = FrameParser()
    frames = parser.feed(b"\x00\xff" + good)
    assert len(frames) == 1
    assert parser.discarded_bytes >= 2
    assert frames[0].address == 0x10


def test_parse_buffer_reports_truncated_tail() -> None:
    """An incomplete trailing header stays in truncated_tail."""
    good = encode_frame(sequence=1, kind=KIND_TYPE1, address=1, payload=b"\x01\x02\x03")
    report = parse_buffer(good + SYNC + b"\x11")
    assert len(report.frames) == 1
    assert report.truncated_tail.startswith(SYNC)


def test_fixture_wg_c0_decodes() -> None:
    """A captured WG C0 frame validates against the CRC rules."""
    raw = (FIXTURES / "wg_c0_frame.bin").read_bytes()
    frame = decode_frame(raw)
    assert frame.address == ADDR_WG1000
    assert frame.payload.startswith(b"\xc0\x00")


def test_sample_bus_chunk_has_many_frames() -> None:
    """The multi-frame fixture parses without inventing peers."""
    raw = (FIXTURES / "sample_bus_chunk.bin").read_bytes()
    report = parse_buffer(raw)
    assert len(report.frames) >= 10
    assert report.crc_failures == 0


def test_bad_kind_rejected() -> None:
    """Unsupported kinds raise ProtocolError."""
    with pytest.raises(ProtocolError, match="unsupported"):
        encode_frame(sequence=0, kind=3, address=1, payload=b"\x00")
