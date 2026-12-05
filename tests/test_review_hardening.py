"""Hardening and coverage for PR #28 review findings."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

import pyatmos_serial.__main__ as cli
import pyatmos_serial.port as port_mod
from pyatmos_serial.diagnostics.iter_frames import load_capture
from pyatmos_serial.diagnostics.trace import trace_frames
from pyatmos_serial.errors import ProtocolError
from pyatmos_serial.feed import AtmosSerialFeed, EventBus
from pyatmos_serial.protocol.constants import (
    ADDR_C0_REPLY,
    ADDR_DISPLAY,
    ADDR_IDENTIFY_REPLY,
    ADDR_WG1000,
    KIND_TYPE1,
    KIND_TYPE2,
    KIND_TYPE_F,
    MAX_FRAME_BYTES,
    MAX_PAYLOAD_LEN,
    SYNC,
)
from pyatmos_serial.protocol.crc import header_crc, payload_crc
from pyatmos_serial.protocol.frame import (
    AtmosnetFrame,
    FrameParser,
    decode_frame,
    decode_frames,
    encode_frame,
    expected_frame_size,
    iter_raw_frames,
    parse_buffer,
)
from pyatmos_serial.protocol.half import quantity_to_half
from pyatmos_serial.telemetry.decoders.c0_reply import decode_c0_reply
from pyatmos_serial.telemetry.decoders.c0_wg import decode_c0_wg
from pyatmos_serial.telemetry.decoders.display import (
    _display_records,
    _line_observations,
    _number_in_field,
    _record_observations,
    _record_region,
    assemble_display_record_stream,
    decode_display,
    decode_display_payloads,
)
from pyatmos_serial.telemetry.decoders.identify import decode_identify
from pyatmos_serial.telemetry.observation import Observation, ObservationBatch
from pyatmos_serial.telemetry.peers import PeerInventory
from pyatmos_serial.telemetry.pipeline import TelemetryPipeline

FIXTURES = Path(__file__).parent / "fixtures"


def test_expected_frame_size_rejects_bad_headers() -> None:
    """Sync, length, and CRC guards raise ProtocolError."""
    with pytest.raises(ProtocolError, match="too short"):
        expected_frame_size(b"\xee\xbb")
    with pytest.raises(ProtocolError, match="sync"):
        expected_frame_size(b"\x00\x00\x11\x00\x00\x01\x00\x00")
    head = bytes([0x11]) + (1).to_bytes(3, "big") + bytes([0])
    bad = SYNC + head + bytes([(header_crc(head) + 1) & 0xFF])
    with pytest.raises(ProtocolError, match="header CRC"):
        expected_frame_size(bad)


def test_decode_frame_rejects_length_and_payload_crc() -> None:
    """Complete-frame validation rejects length and payload CRC mismatches."""
    raw = encode_frame(sequence=1, kind=KIND_TYPE1, address=1, payload=b"\x01\x02\x03")
    with pytest.raises(ProtocolError, match="length mismatch"):
        decode_frame(raw + b"\x00")
    broken = bytearray(raw)
    broken[-1] ^= 0xFF
    with pytest.raises(ProtocolError, match="payload CRC"):
        decode_frame(bytes(broken))


def test_encode_frame_argument_guards() -> None:
    """Encode rejects out-of-range sequence, address, payload, and kinds."""
    with pytest.raises(ProtocolError, match="sequence"):
        encode_frame(sequence=16, kind=KIND_TYPE1, address=1, payload=b"\x00")
    with pytest.raises(ProtocolError, match="address"):
        encode_frame(sequence=0, kind=KIND_TYPE1, address=0x1000000, payload=b"\x00")
    with pytest.raises(ProtocolError, match="header-only"):
        encode_frame(sequence=0, kind=KIND_TYPE_F, address=1, payload=b"\x00")
    with pytest.raises(ProtocolError, match="too long"):
        encode_frame(sequence=0, kind=KIND_TYPE1, address=1, payload=bytes(MAX_PAYLOAD_LEN + 1))
    with pytest.raises(ProtocolError, match="need a payload"):
        encode_frame(sequence=0, kind=KIND_TYPE1, address=1, payload=b"")


def test_parser_buffer_cap_and_reset() -> None:
    """Parser rejects tiny caps, trims overflow, and reset clears counters."""
    with pytest.raises(ProtocolError, match="buffer limit"):
        FrameParser(max_buffer_bytes=10)
    parser = FrameParser(max_buffer_bytes=MAX_FRAME_BYTES)
    frames = parser.feed(b"\x00" * (MAX_FRAME_BYTES + 50) + SYNC[:1])
    assert frames == ()
    assert parser.discarded_bytes >= 50
    good = encode_frame(sequence=1, kind=KIND_TYPE1, address=1, payload=b"\x01\x02")
    broken = bytearray(good)
    broken[-1] ^= 0x01
    recovered = parser.feed(bytes(broken) + good)
    assert parser.crc_failures >= 1
    assert any(frame.address == 1 for frame in recovered)
    parser.reset()
    assert parser.discarded_bytes == 0
    assert parser.crc_failures == 0


def test_parser_keeps_trailing_ee_and_bad_header_resync() -> None:
    """Trailing 0xEE is retained; bad header CRC advances past the marker."""
    parser = FrameParser()
    parser.feed(b"\x11\x22\xee")
    assert parser.discarded_bytes == 2
    head = bytes([0x31]) + (1).to_bytes(3, "big") + bytes([2])
    bad_header = SYNC + head + bytes([(header_crc(head) + 1) & 0xFF]) + b"\x00\x00"
    parser.feed(bad_header)
    assert parser.crc_failures >= 1


def test_decode_frames_and_iter_raw_frames() -> None:
    """Legacy helpers wrap parse_buffer."""
    raw = encode_frame(sequence=1, kind=KIND_TYPE1, address=2, payload=b"\xaa\xbb")
    frames, tail = decode_frames(raw + SYNC)
    assert len(frames) == 1
    assert tail.startswith(SYNC)
    assert next(iter(iter_raw_frames(raw))).address == 2
    assert decode_frames(b"") == ((), b"")


def test_load_capture_rejects_oversized_file(tmp_path: Path) -> None:
    """Capture loader enforces max_bytes before reading."""
    path = tmp_path / "big.bin"
    path.write_bytes(b"\x00\x01\x02\x03")
    with pytest.raises(ProtocolError, match="max_bytes"):
        load_capture(path, max_bytes=1)


def test_peer_inventory_cap_and_identify() -> None:
    """Peer map drops extras and stores identify on the reply slot."""
    peers = PeerInventory(max_peers=1)
    frame_a = decode_frame(encode_frame(sequence=1, kind=KIND_TYPE1, address=0x10, payload=b"\x01\x02"))
    frame_b = decode_frame(encode_frame(sequence=1, kind=KIND_TYPE1, address=0x20, payload=b"\x01\x02"))
    peers.note_frame(frame_a)
    peers.note_frame(frame_b)
    assert peers.dropped_peers == 1
    assert peers.get(0x20) is None
    # Identify on a full inventory is dropped; a fresh inventory accepts it.
    peers.note_identify(ADDR_IDENTIFY_REPLY, "ignored")
    assert peers.dropped_peers == 2
    fresh = PeerInventory(max_peers=2)
    fresh.note_identify(ADDR_IDENTIFY_REPLY, "AC25 PRG")
    info = fresh.get(ADDR_IDENTIFY_REPLY)
    assert info is not None
    assert info.identify == "AC25 PRG"


async def test_event_bus_queue_bounds() -> None:
    """Event bus rejects bad sizes and drops oldest when full."""
    with pytest.raises(ProtocolError, match="queue size"):
        EventBus(queue_size=0)
    bus = EventBus(queue_size=1)
    updates: list[Observation] = []

    async def collect() -> None:
        async for update in bus.subscribe():
            updates.append(update.observation)
            if len(updates) >= 1:
                return

    collector = asyncio.create_task(collect())
    await asyncio.sleep(0)
    await bus.publish(Observation("a", 1))
    await bus.publish(Observation("b", 2))
    await asyncio.wait_for(collector, timeout=1)
    assert updates[0].key == "b"


async def test_feed_republishes_unchanged_values() -> None:
    """Repeated identical readings still publish for HA freshness."""
    raw = (FIXTURES / "wg_c0_room1.bin").read_bytes()
    source = port_mod.ReplaySource(raw + raw, chunk_size=len(raw))
    feed = AtmosSerialFeed(source)
    room_temp_pubs = 0

    async def collect() -> None:
        nonlocal room_temp_pubs
        async for update in feed.bus.subscribe():
            if update.observation.key == "room_temp" and update.observation.channel == 1:
                room_temp_pubs += 1
                if room_temp_pubs >= 2:
                    return

    collector = asyncio.create_task(collect())
    await asyncio.sleep(0)
    await feed.read_once()
    await feed.read_once()
    await asyncio.wait_for(collector, timeout=1)
    assert room_temp_pubs >= 2
    assert feed.store.get("room_temp", 1) is not None


def test_c0_wg_skips_zero_half_words() -> None:
    """Wire zero means missing for outdoor strips."""
    tag2 = bytes([2, 11, 0]) + bytes(8)
    payload = b"\xc0\x00\x01\x00\x00\x00" + tag2
    frame = decode_frame(encode_frame(sequence=1, kind=KIND_TYPE1, address=ADDR_WG1000, payload=payload))
    assert decode_c0_wg(frame) is None
    bad = decode_frame(
        encode_frame(sequence=1, kind=KIND_TYPE1, address=ADDR_WG1000, payload=b"\xc0\x00\x01\x00\x00\x00\x02\x02")
    )
    assert decode_c0_wg(bad) is None
    assert decode_c0_wg(decode_frame(encode_frame(sequence=1, kind=KIND_TYPE1, address=1, payload=b"\xc0\x00"))) is None


def test_c0_wg_room2_fixture() -> None:
    """Room-2 fixture covers channel 2 decode path."""
    frame = decode_frame((FIXTURES / "wg_c0_room2.bin").read_bytes())
    batch = TelemetryPipeline().decode(frame)
    keys = {(obs.key, obs.channel) for obs in batch.observations}
    assert ("room_temp", 2) in keys


def test_c0_reply_ac22_short_form() -> None:
    """AC22-style FFC0FF payload with 02 03 prefix maps to room channel 2."""
    temp = quantity_to_half(20.0).to_bytes(2, "little")
    humid = quantity_to_half(40.0).to_bytes(2, "little")
    body = b"\x02\x03" + temp + humid
    frame = decode_frame(encode_frame(sequence=1, kind=KIND_TYPE2, address=ADDR_C0_REPLY, payload=body))
    batch = decode_c0_reply(frame)
    assert batch is not None
    by_key = {(obs.key, obs.channel): obs.value for obs in batch.observations}
    assert by_key[("room_temp", 2)] == pytest.approx(20.0)


def test_identify_rejects_short_or_empty() -> None:
    """Identify decoder ignores non-replies and empty product strings."""
    assert decode_identify(decode_frame(encode_frame(sequence=1, kind=KIND_TYPE2, address=1, payload=b"\x01\x00\x00"))) is None
    empty = decode_frame(encode_frame(sequence=1, kind=KIND_TYPE2, address=ADDR_IDENTIFY_REPLY, payload=b"\x01\x00\x00\x00"))
    assert decode_identify(empty) is None
    prefixed = decode_frame(
        encode_frame(
            sequence=1,
            kind=KIND_TYPE2,
            address=ADDR_IDENTIFY_REPLY,
            payload=b"\x01\x00\x04AC25\x00",
        )
    )
    batch = decode_identify(prefixed)
    assert batch is not None
    assert "AC25" in str(batch.observations[0].value)


def test_display_decode_helpers_cover_edges() -> None:
    """Per-frame and concatenated display helpers handle incomplete pages."""
    other = decode_frame(encode_frame(sequence=1, kind=KIND_TYPE1, address=1, payload=b"\x08\x05\x06\x10\x00\x00"))
    assert decode_display(other) is None
    short = decode_frame(encode_frame(sequence=1, kind=KIND_TYPE1, address=ADDR_DISPLAY, payload=b"\x08\x05\x06\x10"))
    assert decode_display(short) is None
    assert decode_display_payloads([]) == ()
    # Single display fixture still yields channel-fallback temps via pipeline.
    batch = TelemetryPipeline().decode(decode_frame((FIXTURES / "display_frame.bin").read_bytes()))
    keys = {obs.key for obs in batch.observations}
    assert "flue_temp" in keys
    assert "flue_fan" in keys


def test_pipeline_unknown_limit_and_display_window() -> None:
    """Unknown payload list is capped; display window recovers captions."""
    pipeline = TelemetryPipeline()
    pipeline._unknown_limit = 1
    noise = decode_frame(encode_frame(sequence=1, kind=KIND_TYPE1, address=0xABCDEF, payload=b"\x99\x88\x77"))
    assert pipeline.decode(noise).unknown is True
    assert pipeline.decode(noise).unknown is True
    assert len(pipeline.unknown_payloads) == 1

    display = [
        frame for frame in parse_buffer(load_capture(FIXTURES / "acd16d_prg206_info.hex")).frames if frame.address == ADDR_DISPLAY
    ]
    latest: dict[tuple[str, int | None], object] = {}
    for frame in display:
        for obs in pipeline.decode(frame).observations:
            latest[(obs.key, obs.channel)] = obs.value
    assert ("solar_pump", None) in latest
    assert ("outdoor_temp", None) in latest


def test_trace_filters_and_cli_trace_address(capsys: pytest.CaptureFixture[str]) -> None:
    """Trace filters by address/kind/prefix; CLI --address works."""
    raw = (FIXTURES / "sample_bus_chunk.bin").read_bytes()
    frames = list(iter_raw_frames(raw))
    filtered = trace_frames(frames, address=ADDR_WG1000, kind=KIND_TYPE1, payload_prefix=b"\xc0")
    assert all(item.address == f"{ADDR_WG1000:06X}" for item in filtered)
    assert cli.main(["trace", str(FIXTURES / "sample_bus_chunk.bin"), "--address", "0B0001", "--limit", "1"]) == 0
    assert "0B0001" in capsys.readouterr().out


async def test_replay_rejects_bad_chunk_and_read_size() -> None:
    """ReplaySource validates chunk_size and max_bytes."""
    with pytest.raises(ProtocolError, match="chunk size"):
        port_mod.ReplaySource(b"\x00", chunk_size=0)
    source = port_mod.ReplaySource(b"\x01\x02", chunk_size=2)
    with pytest.raises(ProtocolError, match="read size"):
        await source.read(0)


def test_header_only_type_f_round_trip() -> None:
    """Type F header-only frames round-trip."""
    raw = encode_frame(sequence=1, kind=KIND_TYPE_F, address=0)
    frame = decode_frame(raw)
    assert frame.kind == KIND_TYPE_F
    assert payload_crc(b"") == 0


def test_cli_module_main_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    """``python -m`` entrypoint exits through ``main``; unknown command returns 1."""
    import argparse
    import runpy
    import sys

    monkeypatch.setattr(sys, "argv", ["pyatmos_serial", "peers", str(FIXTURES / "sample_bus_chunk.bin")])
    with pytest.raises(SystemExit) as exited:
        runpy.run_module("pyatmos_serial", run_name="__main__")
    assert exited.value.code == 0

    class _Args:
        command = "nope"

    monkeypatch.setattr(argparse.ArgumentParser, "parse_args", lambda self, args=None: _Args())
    assert cli.main([]) == 1


def test_cli_trace_filters_all_addresses(capsys: pytest.CaptureFixture[str]) -> None:
    """Trace with an unmatched --address walks the loop without printing."""
    chunk = str(FIXTURES / "sample_bus_chunk.bin")
    assert cli.main(["trace", chunk, "--address", "FFFFFF", "--limit", "5"]) == 0
    assert capsys.readouterr().out == ""


def test_expected_frame_size_header_only() -> None:
    """Type 4/F headers report an 8-byte frame; unknown kinds raise."""
    raw = encode_frame(sequence=1, kind=KIND_TYPE_F, address=0)
    assert expected_frame_size(raw) == 8
    head = bytes([0x13]) + (1).to_bytes(3, "big") + bytes([0])
    weird = SYNC + head + bytes([header_crc(head)])
    with pytest.raises(ProtocolError, match="unsupported"):
        expected_frame_size(weird)


def test_trace_negative_filters() -> None:
    """Kind and payload-prefix filters skip non-matching frames."""
    frame = decode_frame(encode_frame(sequence=1, kind=KIND_TYPE1, address=1, payload=b"\x01\x02"))
    assert trace_frames([frame], kind=KIND_TYPE2) == []
    assert trace_frames([frame], payload_prefix=b"\xff") == []


async def test_session_observations_without_background_loop() -> None:
    """Session.observations yields updates when the feed is driven manually."""
    from pyatmos_serial.feed import ObservationUpdate
    from pyatmos_serial.session import AtmosSerialSession

    raw = (FIXTURES / "wg_c0_room1.bin").read_bytes()
    source = port_mod.ReplaySource(raw, chunk_size=len(raw))
    session = AtmosSerialSession(source)
    updates: list[ObservationUpdate] = []

    async def collect() -> None:
        async for update in session.observations():
            updates.append(update)
            return

    collector = asyncio.create_task(collect())
    await asyncio.sleep(0)
    await session.feed.read_once()
    await asyncio.wait_for(collector, timeout=1)
    assert updates
    assert updates[0].observation.key


def test_c0_wg_short_payload_and_unknown_sub() -> None:
    """WG C0 rejects short bodies and ignores unknown tag2 subtypes."""
    short = decode_frame(encode_frame(sequence=1, kind=KIND_TYPE1, address=ADDR_WG1000, payload=b"\xc0\x00\x01"))
    assert decode_c0_wg(short) is None
    # size < 2 breaks the walk with no observations.
    tiny = decode_frame(
        encode_frame(sequence=1, kind=KIND_TYPE1, address=ADDR_WG1000, payload=b"\xc0\x00\x01\x00\x00\x00\x02\x01")
    )
    assert decode_c0_wg(tiny) is None
    # Unknown subtype returns empty from _tag2 → overall None.
    unknown = bytes([2, 5, 9, 0, 0])
    payload = b"\xc0\x00\x01\x00\x00\x00" + unknown
    frame = decode_frame(encode_frame(sequence=1, kind=KIND_TYPE1, address=ADDR_WG1000, payload=payload))
    assert decode_c0_wg(frame) is None


def test_identify_rejects_wrong_status() -> None:
    """Identify requires status byte 0x01."""
    frame = decode_frame(encode_frame(sequence=1, kind=KIND_TYPE2, address=ADDR_IDENTIFY_REPLY, payload=b"\x00\x00\x00\x00"))
    assert decode_identify(frame) is None


def test_display_private_edge_paths() -> None:
    """Drive truncated pages, bad terminators, and line-observation edges."""
    # Cursor=0 needs 11-byte header before records.
    with pytest.raises(ValueError, match="truncated"):
        _display_records(b"\x08\x05\x06\x10\x00\x00\x00\x00")
    # Envelope only (cursor != 0): empty region, no truncate error.
    assert _display_records(b"\x08\x05\x06\x10\x01\x00") == []
    # Incomplete trailing header bytes → break without error.
    prefix = b"\x08\x05\x06\x10\x01\x00"  # cursor != 0 → offset 6
    assert _display_records(prefix + b"\x00\x01\x02") == []
    # Record claims more text than remains.
    header = bytes([1, 0, 0, 0x14, 0x03, 0, 0, 0xF6, 0x03, 20])
    assert _display_records(prefix + header + b"hi") == []
    # Bad NUL terminator.
    header2 = bytes([1, 0, 0, 0x14, 0x03, 0, 0, 0xF6, 0x03, 2])
    with pytest.raises(ValueError, match="terminator"):
        _display_records(prefix + header2 + b"ABXno")
    # ValueError path in decode_display.
    bad = decode_frame(
        encode_frame(
            sequence=1,
            kind=KIND_TYPE1,
            address=ADDR_DISPLAY,
            payload=prefix + header2 + b"ABX",
        )
    )
    assert decode_display(bad) is None

    assert _record_observations({"body": "x", "title": 1}, 0, 0.0) == ()
    assert _line_observations(b"\xff\x00\x00", caption=9999, first=0, second=0, group=0, address=0, stamp=0.0) == ()
    assert _line_observations(b"\xff\x01\x00", caption=1260, first=0, second=0, group=0, address=0, stamp=0.0) == ()
    assert _line_observations(b"nope", caption=1014, first=0, second=0, group=0, address=0, stamp=0.0) == ()
    assert (
        _line_observations(
            b"1 `C / 2 `C",
            caption=9999,
            first=0x0627,
            second=0,
            group=0,
            address=0,
            stamp=0.0,
        )
        == ()
    )
    assert _number_in_field("abc", 0) is None
    assert _number_in_field("1", 5) is None
    assert _number_in_field("1/2", 1) == pytest.approx(2.0)


def test_unsupported_kind_is_not_crc_failure() -> None:
    """Valid header CRC with an unsupported kind does not bump crc_failures."""
    head = bytes([0x13]) + (1).to_bytes(3, "big") + bytes([0])
    weird = SYNC + head + bytes([header_crc(head)])
    parser = FrameParser()
    assert parser.feed(weird) == ()
    assert parser.crc_failures == 0
    assert parser.discarded_bytes >= 1


async def test_replay_source_parks_at_eof_until_close() -> None:
    """Exhausted replay waits for close (or idle timeout) instead of spinning."""
    source = port_mod.ReplaySource(b"\x01\x02", chunk_size=2, idle_timeout=30.0)
    assert await source.read(8) == b"\x01\x02"
    task = asyncio.create_task(source.read(8))
    await asyncio.sleep(0.05)
    assert not task.done()
    await source.close()
    assert await asyncio.wait_for(task, timeout=1) == b""


async def test_replay_source_idle_timeout_returns_empty() -> None:
    """At EOF, empty bytes arrive after idle_timeout when close is not called."""
    source = port_mod.ReplaySource(b"\x01", chunk_size=1, idle_timeout=0.05)
    assert await source.read(8) == b"\x01"
    assert await asyncio.wait_for(source.read(8), timeout=1) == b""
    with pytest.raises(ProtocolError, match="idle timeout"):
        port_mod.ReplaySource(b"\x00", idle_timeout=0)


async def test_feed_trims_last_batches() -> None:
    """Feed keeps only the newest decoded batches."""
    raw = (FIXTURES / "wg_c0_room1.bin").read_bytes()
    source = port_mod.ReplaySource(raw * 40, chunk_size=len(raw), idle_timeout=0.05)
    feed = AtmosSerialFeed(source)
    for _ in range(40):
        await feed.read_once()
    assert len(feed.last_batches) == 32


async def test_feed_start_reuses_task_and_stop_without_start() -> None:
    """Second start keeps the same task; stop is safe before start."""
    source = port_mod.ReplaySource(b"\x01\x02", chunk_size=2, idle_timeout=0.05)
    feed = AtmosSerialFeed(source)
    await feed.stop()
    first = feed.start()
    second = feed.start()
    assert first is second
    await feed.stop()


async def test_feed_loop_reraises_source_errors() -> None:
    """Unexpected source failures are logged and re-raised from the listen task."""

    class _Boom:
        async def read(self, max_bytes: int) -> bytes:
            del max_bytes
            raise RuntimeError("boom")

        async def close(self) -> None:
            return None

    feed = AtmosSerialFeed(_Boom())
    task = feed.start()
    with pytest.raises(RuntimeError, match="boom"):
        await asyncio.wait_for(task, timeout=1)


async def test_serial_port_open_close_branches(monkeypatch: pytest.MonkeyPatch) -> None:
    """Cover SerialPortSource open/read/close branches without a real device."""

    class _Fake:
        def __init__(self) -> None:
            self.closed = False

        def read(self, size: int = 1) -> bytes:
            return b"\x00" * size

        def close(self) -> None:
            self.closed = True

    fake = _Fake()
    monkeypatch.setattr("pyatmos_serial.port._open_port", lambda _settings: fake)
    source = port_mod.SerialPortSource(port_mod.SerialSettings(port="/dev/ttyUSB0"))
    await source.open()
    await source.open()
    assert await source.read(2) == b"\x00\x00"
    await source.close()
    await source.close()
    assert fake.closed


def test_open_port_validates_and_opens(monkeypatch: pytest.MonkeyPatch) -> None:
    """``_open_port`` rejects an empty port string and opens via pyserial."""
    with pytest.raises(ProtocolError, match="empty"):
        port_mod._open_port(port_mod.SerialSettings(port="   "))

    class _Serial:
        def __init__(self, **kwargs: object) -> None:
            self.kwargs = kwargs

        def read(self, size: int = 1) -> bytes:
            del size
            return b""

        def close(self) -> None:
            return None

    monkeypatch.setitem(__import__("sys").modules, "serial", type("m", (), {"Serial": _Serial})())
    opened = port_mod._open_port(port_mod.SerialSettings(port="/dev/ttyUSB0"))
    assert opened is not None


def test_record_region_rejects_short_envelope() -> None:
    """Display envelope shorter than six bytes yields an empty region."""
    assert _record_region(b"\x08\x05") == b""
    assert _record_region(b"\x00\x01\x02\x03\x04\x05") == b""


def test_display_split_caption_across_enveloped_pages() -> None:
    """A caption record split across two page envelopes still decodes."""
    body = b"3,6 `C"
    # style=1 option=0 group=1 first=788 second=0 title=1014 size=len(body)
    record = bytes([1, 0, 1, 0x14, 0x03, 0, 0, 0xF6, 0x03, len(body)]) + body + b"\x00"
    mid = 12
    page_a = b"\x08\x05\x06\x10\x01\x00" + record[:mid]
    page_b = b"\x08\x05\x06\x10\x02\x00" + record[mid:]
    stream = assemble_display_record_stream([page_a, page_b])
    assert stream == record
    obs = decode_display_payloads([page_a, page_b])
    assert any(item.key == "outdoor_temp" and item.value == pytest.approx(3.6) for item in obs)


def test_c0_wg_skips_individual_zero_fields() -> None:
    """Each zero half-word is omitted while sibling fields still decode."""
    comfort = quantity_to_half(21.0).to_bytes(2, "little")
    reduced = quantity_to_half(18.0).to_bytes(2, "little")
    # data[0]=sub, [2]=temp, [4]=humid, [17]=comfort, [19]=reduced
    room_data = bytes([1, 0]) + b"\x00\x00" + b"\x00\x00" + bytes(11) + comfort + reduced
    room = bytes([2, 2 + len(room_data)]) + room_data

    outdoor_max = quantity_to_half(10.0).to_bytes(2, "little")
    # data[0]=sub, [3..]=af,af_min,af_max
    outdoor_data = bytes([0, 0, 0]) + b"\x00\x00" + b"\x00\x00" + outdoor_max
    outdoor = bytes([2, 2 + len(outdoor_data)]) + outdoor_data

    wf = quantity_to_half(45.0).to_bytes(2, "little")
    boiler = bytes([2, 24, 5, 0x0B]) + b"\x00\x00" + b"\x00\x00" + bytes(11) + b"\x00\x00" + wf + b"\x00"

    payload = b"\xc0\x00\x01\x00\x00\x00" + room + outdoor + boiler
    frame = decode_frame(encode_frame(sequence=1, kind=KIND_TYPE1, address=ADDR_WG1000, payload=payload))
    batch = decode_c0_wg(frame)
    assert batch is not None
    keys = {obs.key for obs in batch.observations}
    assert "room_temp" not in keys
    assert "room_humidity" not in keys
    assert "comfort_setpoint" in keys
    assert "reduced_setpoint" in keys
    assert "outdoor_temp" not in keys
    assert "outdoor_temp_min" not in keys
    assert "outdoor_temp_max" in keys
    # WF-only → boiler water; SF missing → no DHW.
    assert "dhw_temp" not in keys
    assert "boiler_temp" in keys

    # SF present, WF missing (SF = DHW tank).
    sf = quantity_to_half(58.0).to_bytes(2, "little")
    boiler_sf_only = bytes([2, 24, 5, 0x0B]) + sf + b"\x00\x00" + bytes(11) + b"\x00\x00" + b"\x00\x00" + b"\x00"
    sf_batch = decode_c0_wg(
        decode_frame(
            encode_frame(
                sequence=1,
                kind=KIND_TYPE1,
                address=ADDR_WG1000,
                payload=b"\xc0\x00\x01\x00\x00\x00" + boiler_sf_only,
            )
        )
    )
    assert sf_batch is not None
    assert {obs.key for obs in sf_batch.observations} == {"dhw_temp"}

    # Explicit false branches for setpoints and boiler/DHW when everything is zero.
    zero_room = bytes([2, 23, 1, 0]) + bytes(20)
    zero_boiler = bytes([2, 24, 5, 0x0B]) + bytes(20)
    empty = decode_c0_wg(
        decode_frame(
            encode_frame(
                sequence=1,
                kind=KIND_TYPE1,
                address=ADDR_WG1000,
                payload=b"\xc0\x00\x01\x00\x00\x00" + zero_room + zero_boiler,
            )
        )
    )
    assert empty is None


def test_c0_wg_sub5_emits_dhw_comfort_not_reduced_from_wf() -> None:
    """Tag2 sub5: SF + @17 comfort@ch5 + WF boiler; WF is never reduced_setpoint."""
    sf = quantity_to_half(58.9).to_bytes(2, "little")
    comfort = quantity_to_half(50.0).to_bytes(2, "little")
    wf = quantity_to_half(45.0).to_bytes(2, "little")
    tag2 = bytes([2, 24, 5, 0x0B]) + sf + b"\x00\x00" + bytes(11) + comfort + wf + b"\x00"
    frame = decode_frame(
        encode_frame(
            sequence=1,
            kind=KIND_TYPE1,
            address=ADDR_WG1000,
            payload=b"\xc0\x00\x01\x00\x00\x00" + tag2,
        )
    )
    batch = decode_c0_wg(frame)
    assert batch is not None
    by_key = {obs.key: obs for obs in batch.observations}
    assert set(by_key) == {"dhw_temp", "comfort_setpoint", "boiler_temp"}
    assert by_key["dhw_temp"].value == pytest.approx(58.9)
    assert by_key["comfort_setpoint"].channel == 5
    assert by_key["comfort_setpoint"].value == pytest.approx(50.0)
    assert by_key["boiler_temp"].value == pytest.approx(45.0)
    assert "reduced_setpoint" not in by_key


def test_display_single_page_scan_finds_known_captions() -> None:
    """Envelope strip + scan recovers captions from one AC16D page."""
    payloads = [
        frame.payload
        for frame in parse_buffer(load_capture(FIXTURES / "acd16d_prg206_info.hex")).frames
        if frame.address == ADDR_DISPLAY
    ]
    # First page alone must still yield captions (scan advances past false positives).
    first = decode_display_payloads([payloads[0]])
    assert {item.key for item in first} >= {"boiler_pump", "buffer_temp"}
    # Full cycle still covers solar_pump / outdoor via assembled record stream.
    all_obs = decode_display_payloads(payloads)
    assert {item.key for item in all_obs} >= {"solar_pump", "outdoor_temp"}


def test_snapshot_includes_header_only_frames() -> None:
    """Empty payloads (type 4/F) still count toward the session snapshot."""
    from pyatmos_serial.diagnostics.compare import snapshot_session

    typed = decode_frame(encode_frame(sequence=1, kind=KIND_TYPE_F, address=0x10))
    snap = snapshot_session([typed])
    assert snap.addresses == frozenset({0x10})
    assert snap.payload_prefixes == frozenset()


def test_parser_feed_empty_chunk() -> None:
    """Feeding an empty chunk still drains without treating it as overflow."""
    parser = FrameParser()
    assert parser.feed(b"") == ()
    assert parser.discarded_bytes == 0


def test_identify_without_length_prefix() -> None:
    """Identify body that starts with printable ASCII needs no length skip."""
    frame = decode_frame(
        encode_frame(
            sequence=1,
            kind=KIND_TYPE2,
            address=ADDR_IDENTIFY_REPLY,
            payload=b"\x01\x00AC25 PRG\x00",
        )
    )
    batch = decode_identify(frame)
    assert batch is not None
    assert "AC25" in str(batch.observations[0].value)


def test_pipeline_display_when_per_frame_decode_fails() -> None:
    """Broken display text still runs the window path when decode_display is None."""
    # Prefix matches the pipeline gate; terminator is wrong so decode_display returns None.
    header = bytes([1, 0, 0, 0x14, 0x03, 0, 0, 0xF6, 0x03, 2])
    payload = b"\x08\x05\x06\x10\x01\x00" + header + b"ABX"
    frame = decode_frame(encode_frame(sequence=1, kind=KIND_TYPE1, address=ADDR_DISPLAY, payload=payload))
    batch = TelemetryPipeline().decode(frame)
    assert batch.unknown is False
    assert batch.observations == ()


def test_parse_buffer_keeps_frames_beyond_parser_limit() -> None:
    """Offline parse feeds large captures in chunks instead of trimming the head."""
    from pyatmos_serial.protocol.constants import DEFAULT_PARSER_BUFFER_LIMIT

    unit = encode_frame(sequence=1, kind=KIND_TYPE1, address=0x10, payload=b"\xaa" * 200)
    repeats = (DEFAULT_PARSER_BUFFER_LIMIT // len(unit)) + 5
    report = parse_buffer(unit * repeats)
    assert len(report.frames) == repeats
    assert report.discarded_bytes == 0


async def test_feed_stop_closes_source_after_task_failure() -> None:
    """A failed listen task still closes the byte source from stop()."""

    class BoomSource:
        def __init__(self) -> None:
            self.closed = False
            self._once = False

        async def read(self, max_bytes: int) -> bytes:
            del max_bytes
            if not self._once:
                self._once = True
                return encode_frame(sequence=1, kind=KIND_TYPE1, address=ADDR_WG1000, payload=b"\xc0\x00")
            raise RuntimeError("bus died")

        async def close(self) -> None:
            self.closed = True

    source = BoomSource()
    feed = AtmosSerialFeed(source)
    task = feed.start()
    with pytest.raises(RuntimeError, match="bus died"):
        await asyncio.wait_for(task, timeout=1)
    with pytest.raises(RuntimeError, match="bus died"):
        await feed.stop()
    assert source.closed is True


async def test_feed_stop_after_externally_cancelled_task() -> None:
    """stop() closes the source when the listen task is already cancelled."""

    class IdleSource:
        def __init__(self) -> None:
            self.closed = False
            self._gate = asyncio.Event()

        async def read(self, max_bytes: int) -> bytes:
            del max_bytes
            await self._gate.wait()
            return b""

        async def close(self) -> None:
            self._gate.set()
            self.closed = True

    source = IdleSource()
    feed = AtmosSerialFeed(source)
    task = feed.start()
    await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await feed.stop()
    assert source.closed is True
    assert task.cancelled() is True


def test_c0_reply_skips_zero_half_words() -> None:
    """Compact replies omit missing zero fields like the WG path."""
    # BE temp=0, humid present → humidity only on channel 1.
    humid = quantity_to_half(40.0).to_bytes(2, "big")
    frame = decode_frame(
        encode_frame(
            sequence=1,
            kind=KIND_TYPE2,
            address=ADDR_C0_REPLY,
            payload=b"\x00\x0b\x00\x00" + b"\x00\x00" + humid,
        )
    )
    batch = decode_c0_reply(frame)
    assert batch is not None
    assert {obs.key for obs in batch.observations} == {"room_humidity"}
    # Both zero → None.
    empty = decode_c0_reply(
        decode_frame(
            encode_frame(
                sequence=1,
                kind=KIND_TYPE2,
                address=ADDR_C0_REPLY,
                payload=b"\x00\x0b\x00\x00\x00\x00\x00\x00",
            )
        )
    )
    assert empty is None


def test_display_number_parsing_helpers() -> None:
    """Dot decimals and missing current readings before '/' parse correctly."""
    assert _number_in_field("26.3 °C", 0) == pytest.approx(26.3)
    assert _number_in_field("--- / 21,0", 0) is None
    assert _number_in_field("---/21,0", 1) == pytest.approx(21.0)


def test_display_vf_fallback_uses_flow_channels() -> None:
    """VF1/VF2 fallbacks publish flow_temp with channels 1 and 2."""
    # Minimal pin-code record: title unmapped, first=VF1 (0x062A=1578), body with °C.
    # Use decode_display_payloads path via synthetic assembled region is heavy; call _line_observations.
    from pyatmos_serial.telemetry.decoders.display import _line_observations

    vf1 = _line_observations(
        b"38,0 \x60C",
        caption=9999,
        first=0x062A,
        second=1614,
        group=1,
        address=ADDR_DISPLAY,
        stamp=0.0,
    )
    assert len(vf1) == 1
    assert vf1[0].key == "flow_temp"
    assert vf1[0].channel == 1
    vf2 = _line_observations(
        b"36,5 \x60C",
        caption=9999,
        first=0x062B,
        second=1614,
        group=1,
        address=ADDR_DISPLAY,
        stamp=0.0,
    )
    assert vf2[0].key == "flow_temp"
    assert vf2[0].channel == 2


def test_pipeline_prefers_injected_display_decoder() -> None:
    """Registered decoders run before the built-in display window."""

    def claim_display(frame: AtmosnetFrame, *, now: float | None = None) -> ObservationBatch | None:
        del now
        if frame.address != ADDR_DISPLAY:
            return None
        return ObservationBatch(
            frame_address=frame.address,
            frame_kind=frame.kind,
            observations=(Observation("custom_display", True, source_address=frame.address),),
        )

    raw = (FIXTURES / "display_frame.bin").read_bytes()
    batch = TelemetryPipeline(decoders=(claim_display,)).decode(decode_frame(raw))
    assert [obs.key for obs in batch.observations] == ["custom_display"]


def test_fixture_has_no_live_serial_number() -> None:
    """AC16D hex fixture keeps S/N anonymized."""
    raw = load_capture(FIXTURES / "acd16d_prg206_info.hex")
    assert b"S/N 1710" not in raw
    assert b"S/N 0000" in raw


def test_display_window_does_not_refresh_foreign_or_empty_pages() -> None:
    """Next/empty display pages must not republish unrelated cached captions."""
    display = [
        frame for frame in parse_buffer(load_capture(FIXTURES / "acd16d_prg206_info.hex")).frames if frame.address == ADDR_DISPLAY
    ]
    assert len(display) >= 4
    pipe = TelemetryPipeline()
    alone_boiler = [any(obs.key == "boiler_temp" for obs in decode_display_payloads([frame.payload])) for frame in display]
    idx_with = next(i for i, present in enumerate(alone_boiler) if present)
    idx_without = next(i for i, present in enumerate(alone_boiler) if i > idx_with and not present)
    for index in range(idx_without + 1):
        batch = pipe.decode(display[index], now=float(index))
        if index == idx_without:
            assert all(obs.key != "boiler_temp" for obs in batch.observations)

    # Empty page after real traffic emits nothing.
    empty = decode_frame(
        encode_frame(
            sequence=1,
            kind=KIND_TYPE1,
            address=ADDR_DISPLAY,
            payload=b"\x08\x05\x06\x10\x01\x00" + b"\x00" * 20,
        )
    )
    assert pipe.decode(empty, now=99.0).observations == ()

    # Multi-cycle fixture: pages must not emit keys absent from the page itself
    # unless newly completed by reassembly (strictly more than prior window).
    pipe2 = TelemetryPipeline()
    extras: list[tuple[int, str]] = []
    previous_keys: set[tuple[str, int | None]] = set()
    window: list[bytes] = []
    for index, frame in enumerate(display):
        alone = {(obs.key, obs.channel) for obs in decode_display_payloads([frame.payload])}
        window.append(frame.payload)
        if len(window) > 12:
            del window[:-12]
        prior = {(obs.key, obs.channel) for obs in decode_display_payloads(window[:-1])} if len(window) > 1 else set()
        batch = pipe2.decode(frame, now=float(index))
        for obs in batch.observations:
            key = (obs.key, obs.channel)
            if key not in alone and key in prior:
                extras.append((index, obs.key))
        previous_keys = {(obs.key, obs.channel) for obs in batch.observations} | previous_keys
    assert extras == [], extras
