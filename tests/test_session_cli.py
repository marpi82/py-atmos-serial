"""Session wrapper and remaining CLI commands."""

from __future__ import annotations

from pathlib import Path

import pytest

from pyatmos_serial.__main__ import main
from pyatmos_serial.port import ReplaySource
from pyatmos_serial.protocol.constants import ADDR_WG1000, KIND_TYPE1, KIND_TYPE4
from pyatmos_serial.protocol.frame import decode_frame, encode_frame
from pyatmos_serial.protocol.half import quantity_to_half
from pyatmos_serial.session import AtmosSerialSession
from pyatmos_serial.telemetry.pipeline import TelemetryPipeline

FIXTURES = Path(__file__).parent / "fixtures"


async def test_session_context_manager_reads_capture() -> None:
    """Session starts the feed and exposes peer inventory."""
    raw = (FIXTURES / "sample_bus_chunk.bin").read_bytes()
    source = ReplaySource(raw, chunk_size=128)
    async with AtmosSerialSession(source) as session:
        for _ in range(20):
            await session.feed.read_once()
        assert session.bytes_seen > 0
        assert session.peers.peers()


def test_cli_peers_trace_compare(capsys: pytest.CaptureFixture[str]) -> None:
    """CLI subcommands for peers, trace, and compare exit successfully."""
    chunk = str(FIXTURES / "sample_bus_chunk.bin")
    assert main(["peers", chunk]) == 0
    assert "address" in capsys.readouterr().out
    assert main(["trace", chunk, "--limit", "3"]) == 0
    assert "payload_hex" in capsys.readouterr().out
    assert main(["compare", chunk, chunk]) == 0
    assert "shared_addresses" in capsys.readouterr().out


def test_identify_and_display_decoders() -> None:
    """Boot identify and display fixtures produce observations."""
    pipeline = TelemetryPipeline()
    identify = pipeline.decode(decode_frame((FIXTURES / "identify_reply.bin").read_bytes()))
    assert identify.observations
    assert "AC25" in str(identify.observations[0].value)
    display = pipeline.decode(decode_frame((FIXTURES / "display_frame.bin").read_bytes()))
    assert display.unknown is False


def test_header_only_type4_round_trip() -> None:
    """Type 4 frames encode without a payload."""
    raw = encode_frame(sequence=2, kind=KIND_TYPE4, address=0x123456)
    frame = decode_frame(raw)
    assert frame.kind == KIND_TYPE4
    assert frame.payload == b""


def test_c0_wg_rtc_and_boiler_slots() -> None:
    """Tag3 RTC and tag2 sub5 boiler/DHW fields decode when present."""
    # Minimal C0 with RTC tag3 and boiler tag2 sub5.
    rtc = bytes([3, 11, 0xA3, 12, 30, 0, 1, 2, 0xE6, 0x07, 1])
    sf = quantity_to_half(58.8).to_bytes(2, "little")
    wf = quantity_to_half(45.0).to_bytes(2, "little")
    tag2 = bytes([2, 24, 5, 0x0B]) + sf + b"\x00\x00" + bytes(11) + b"\x00\x00" + wf + b"\x00"
    payload = b"\xc0\x00\x01\x00\x00\x00" + rtc + tag2
    frame = decode_frame(encode_frame(sequence=1, kind=KIND_TYPE1, address=ADDR_WG1000, payload=payload))
    batch = TelemetryPipeline().decode(frame)
    by_key = {obs.key: obs.value for obs in batch.observations}
    assert "rtc" in by_key
    assert by_key["dhw_temp"] == pytest.approx(58.8)  # SF channel
    assert by_key["boiler_temp"] == pytest.approx(45.0)  # WF channel


def test_c0_wg_rooms_fixture_rtc_and_boiler() -> None:
    """Captured ``wg_c0_rooms.bin`` exercises RTC + SF/WF offsets."""
    frame = decode_frame((FIXTURES / "wg_c0_rooms.bin").read_bytes())
    batch = TelemetryPipeline().decode(frame)
    by_key = {obs.key: obs.value for obs in batch.observations}
    assert isinstance(by_key["rtc"], dict)
    assert by_key["rtc"]["year"] == 2026
    assert by_key["dhw_temp"] == pytest.approx(58.9)
    assert by_key["boiler_temp"] == pytest.approx(45.0)
