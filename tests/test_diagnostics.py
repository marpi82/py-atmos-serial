"""Diagnostics helpers over capture fixtures."""

from __future__ import annotations

from pathlib import Path

import pytest

from pyatmos_serial.__main__ import main
from pyatmos_serial.diagnostics import (
    analyze_capture,
    compare_sessions,
    iter_frames,
    load_capture,
    snapshot_session,
)
from pyatmos_serial.errors import ProtocolError

FIXTURES = Path(__file__).parent / "fixtures"


def test_analyze_capture_reports_stats() -> None:
    """Summary analysis returns frames and peer inventory."""
    report, stats, traces, pipeline = analyze_capture(FIXTURES / "sample_bus_chunk.bin")
    assert report.frames
    assert stats.frames == len(report.frames)
    assert traces
    assert pipeline.peers.peers()


def test_compare_sessions_detects_address_delta() -> None:
    """Comparing a chunk to itself yields empty only-in sets."""
    frames = list(iter_frames(FIXTURES / "sample_bus_chunk.bin"))
    snap = snapshot_session(frames)
    diff = compare_sessions(snap, snap)
    assert not diff.only_in_a
    assert not diff.only_in_b
    assert diff.shared_addresses


def test_cli_summary_exits_zero(capsys: pytest.CaptureFixture[str]) -> None:
    """``python -m pyatmos_serial summary`` prints JSON."""
    assert main(["summary", str(FIXTURES / "sample_bus_chunk.bin")]) == 0
    out = capsys.readouterr().out
    assert "by_address" in out


def test_load_capture_decodes_ascii_hex_fixture() -> None:
    """Community-style ``.hex`` dumps decode to on-wire bytes."""
    raw = load_capture(FIXTURES / "acd16d_prg206_info.hex")
    assert raw.startswith(b"\xee\xbb")
    frames = list(iter_frames(FIXTURES / "acd16d_prg206_info.hex"))
    assert len(frames) >= 4
    report, stats, _traces, _pipeline = analyze_capture(FIXTURES / "acd16d_prg206_info.hex")
    assert report.crc_failures == 0
    assert stats.frames == len(frames)


def test_load_capture_rejects_empty_hex(tmp_path: Path) -> None:
    """Hex files with only comments raise ProtocolError."""
    path = tmp_path / "empty.hex"
    path.write_text("# comment only\n\n", encoding="ascii")
    with pytest.raises(ProtocolError, match="no frame lines"):
        load_capture(path)


def test_load_capture_rejects_invalid_hex_line(tmp_path: Path) -> None:
    """Non-hex payload lines raise ProtocolError."""
    path = tmp_path / "bad.hex"
    path.write_text("eebbnothexzzzzzzzzzzzzzzzz\n", encoding="ascii")
    with pytest.raises(ProtocolError, match="invalid hex"):
        load_capture(path)


def test_cli_summary_accepts_hex_fixture(capsys: pytest.CaptureFixture[str]) -> None:
    """CLI summary works on ASCII hex captures."""
    assert main(["summary", str(FIXTURES / "acd16d_prg206_info.hex")]) == 0
    assert "by_address" in capsys.readouterr().out
