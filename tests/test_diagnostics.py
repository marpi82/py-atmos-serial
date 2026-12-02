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


def test_load_capture_sniffs_hex_without_hex_suffix(tmp_path: Path) -> None:
    """ASCII hex content is decoded even when the path is not ``*.hex``."""
    # Copy one real frame line from the community fixture (no .hex suffix).
    frame_line = next(
        line.strip()
        for line in (FIXTURES / "acd16d_prg206_info.hex").read_text(encoding="ascii").splitlines()
        if line.strip() and not line.strip().startswith("#")
    )
    path = tmp_path / "capture.txt"
    path.write_text(f"# comment\n\n{frame_line}\n", encoding="ascii")
    raw = load_capture(path)
    assert raw.startswith(b"\xee\xbb")


def test_load_capture_sniff_rejects_non_hex_ascii(tmp_path: Path) -> None:
    """Plain text without hex frame lines stays raw bytes."""
    path = tmp_path / "notes.txt"
    path.write_text("not a capture\nshort abcd\ngggggggggggggggg\n", encoding="ascii")
    assert load_capture(path) == path.read_bytes()


def test_load_capture_sniff_rejects_non_ascii(tmp_path: Path) -> None:
    """High bytes without NULs are treated as binary, not hex text."""
    path = tmp_path / "noise.cap"
    path.write_bytes(b"ascii-prefix-" + bytes(range(128, 160)))
    assert load_capture(path) == path.read_bytes()


def test_load_capture_sniff_rejects_nul_prefix(tmp_path: Path) -> None:
    """NUL in the sample window forces the binary path."""
    path = tmp_path / "with_nul.cap"
    path.write_bytes(b"eebb\x00" + b"11" * 20)
    assert load_capture(path) == path.read_bytes()


def test_load_capture_empty_file_is_raw(tmp_path: Path) -> None:
    """Empty non-``.hex`` captures return empty bytes."""
    path = tmp_path / "empty.bin"
    path.write_bytes(b"")
    assert load_capture(path) == b""


def test_load_capture_sniffs_space_separated_hex(tmp_path: Path) -> None:
    """Space-separated hex dumps are sniffed the same as compact lines."""
    frame_line = next(
        line.strip()
        for line in (FIXTURES / "acd16d_prg206_info.hex").read_text(encoding="ascii").splitlines()
        if line.strip() and not line.strip().startswith("#")
    )
    spaced = " ".join(frame_line[i : i + 2] for i in range(0, len(frame_line), 2))
    path = tmp_path / "spaced.cap"
    path.write_text(spaced + "\n", encoding="ascii")
    assert load_capture(path).startswith(b"\xee\xbb")
