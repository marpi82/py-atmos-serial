"""Payload decoders and peer inventory."""

from __future__ import annotations

from pathlib import Path

import pytest

from pyatmos_serial.protocol.constants import ADDR_C0_REPLY, ADDR_DISPLAY, ADDR_WG1000, KIND_TYPE1
from pyatmos_serial.protocol.frame import decode_frame, encode_frame, parse_buffer
from pyatmos_serial.telemetry.decoders.display import decode_display_payloads
from pyatmos_serial.telemetry.pipeline import TelemetryPipeline

FIXTURES = Path(__file__).parent / "fixtures"


def _load_hex_frames(path: Path) -> bytes:
    """Join hex wire frames from a community-style fixture file."""
    chunks: list[bytes] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        chunks.append(bytes.fromhex(stripped))
    return b"".join(chunks)


def test_c0_wg_outdoor_and_rooms() -> None:
    """WG C0 tag2 outdoor strip and room blocks decode to observations."""
    pipeline = TelemetryPipeline()
    outdoor = pipeline.decode(decode_frame((FIXTURES / "wg_c0_frame.bin").read_bytes()))
    keys = {obs.key for obs in outdoor.observations}
    assert "outdoor_temp" in keys
    room = pipeline.decode(decode_frame((FIXTURES / "wg_c0_room1.bin").read_bytes()))
    by_key = {(obs.key, obs.channel): obs.value for obs in room.observations}
    assert by_key[("room_temp", 1)] == pytest.approx(17.4)
    assert by_key[("room_humidity", 1)] == pytest.approx(31.5)


def test_c0_reply_ac25_short() -> None:
    """Shared FFC0FF reply carries room 1 temp/humidity in BE half words."""
    pipeline = TelemetryPipeline()
    batch = pipeline.decode(decode_frame((FIXTURES / "type2_ack.bin").read_bytes()))
    assert batch.frame_address == ADDR_C0_REPLY
    by_key = {(obs.key, obs.channel): obs.value for obs in batch.observations}
    assert by_key[("room_temp", 1)] == pytest.approx(17.4)
    assert by_key[("room_humidity", 1)] == pytest.approx(31.5)


def test_missing_wg_is_not_an_error() -> None:
    """A frame for another peer still updates inventory without failing."""
    pipeline = TelemetryPipeline()
    raw = (FIXTURES / "type2_ack.bin").read_bytes()
    batch = pipeline.decode(decode_frame(raw))
    assert batch.unknown is False
    assert ADDR_WG1000 not in pipeline.peers.addresses()
    assert ADDR_C0_REPLY in pipeline.peers.addresses()
    assert pipeline.peers.summary()[0]["address"] == f"{ADDR_C0_REPLY:06X}"


def test_unknown_payload_is_recorded() -> None:
    """Unmapped payloads are kept for further reverse engineering."""
    pipeline = TelemetryPipeline()
    frame = decode_frame(encode_frame(sequence=1, kind=KIND_TYPE1, address=0xABCDEF, payload=b"\x99\x88\x77"))
    batch = pipeline.decode(frame)
    assert batch.unknown is True
    assert pipeline.unknown_payloads
    assert pipeline.unknown_payloads[0]["address"] == "ABCDEF"


def test_display_frame_channel_fallback() -> None:
    """Pin / function codes on a single display page become semantic keys."""
    pipeline = TelemetryPipeline()
    batch = pipeline.decode(decode_frame((FIXTURES / "display_frame.bin").read_bytes()))
    by_key = {obs.key: obs for obs in batch.observations}
    assert by_key["flue_temp"].value == pytest.approx(26.3)
    assert by_key["flue_fan"].value is False
    assert by_key["flue_fan"].raw_fields["caption_id"] == 1266


def test_acd16d_info_fixture_captions() -> None:
    """AC16D PRG 2.06 info push yields engineering observations from captions."""
    report = parse_buffer(_load_hex_frames(FIXTURES / "acd16d_prg206_info.hex"))
    assert report.crc_failures == 0
    display = [frame for frame in report.frames if frame.address == ADDR_DISPLAY]
    assert len(display) >= 4

    pipeline = TelemetryPipeline()
    latest: dict[tuple[str, int | None], object] = {}
    for frame in display:
        for obs in pipeline.decode(frame).observations:
            latest[(obs.key, obs.channel)] = obs.value

    assert latest[("outdoor_temp", None)] == pytest.approx(3.6)
    assert latest[("flow_temp", 1)] == pytest.approx(38.0)
    assert latest[("flow_setpoint", 1)] == pytest.approx(39.3)
    assert latest[("burner", None)] is False
    assert latest[("circuit_pump", 1)] is True
    assert latest[("burner_hours", None)] == pytest.approx(109.0)

    # Cross-frame concatenation must recover the same caption coverage.
    joined = decode_display_payloads([frame.payload for frame in display])
    joined_keys = {(obs.key, obs.channel) for obs in joined}
    assert ("outdoor_temp", None) in joined_keys
    assert ("solar_pump", None) in joined_keys
