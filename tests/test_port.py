"""Port settings are validated before any device is opened."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from pyatmos_serial.errors import NotOpenError, ProtocolError
from pyatmos_serial.port import (
    ReplaySource,
    SerialPortSource,
    SerialSettings,
    UnarmedByteSink,
)
from pyatmos_serial.protocol.constants import DEFAULT_BAUDRATE, DEFAULT_PARITY


class _FakePort:
    def __init__(self) -> None:
        self.closed = False

    def read(self, size: int = 1) -> bytes:
        del size
        return b""

    def close(self) -> None:
        self.closed = True


def test_settings_default_to_observed_atmosnet_uart() -> None:
    """Defaults match the captured 57600 8E1 profile."""
    settings = SerialSettings(port="/dev/ttyUSB0")
    assert settings.baudrate == DEFAULT_BAUDRATE
    assert settings.bytesize == 8
    assert settings.parity == DEFAULT_PARITY
    assert settings.stopbits == 1
    with pytest.raises(ValidationError):
        SerialSettings(port="", baudrate=9600)
    with pytest.raises(ValidationError):
        SerialSettings(port="/dev/ttyUSB0", baudrate=0)


async def test_read_before_open_fails() -> None:
    """The source does not open the device implicitly."""
    source = SerialPortSource(SerialSettings(port="/dev/ttyUSB0"))
    with pytest.raises(NotOpenError):
        await source.read(8)


async def test_non_positive_read_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    """A zero-length read is rejected after the port is open."""
    fake = _FakePort()
    monkeypatch.setattr("pyatmos_serial.port._open_port", lambda _settings: fake)
    source = SerialPortSource(SerialSettings(port="/dev/ttyUSB0"))
    await source.open()
    with pytest.raises(ProtocolError, match="read size"):
        await source.read(0)
    await source.close()
    assert fake.closed


async def test_replay_source_yields_chunks() -> None:
    """Replay feeds capture bytes without a serial device."""
    source = ReplaySource(b"\x01\x02\x03\x04", chunk_size=2)
    assert await source.read(8) == b"\x01\x02"
    assert await source.read(8) == b"\x03\x04"
    assert await source.read(8) == b""
    await source.close()
    assert await source.read(8) == b""


async def test_unarmed_byte_sink_refuses_write() -> None:
    """TX placeholder documents the unarmed direction until encode exists."""
    sink = UnarmedByteSink()
    with pytest.raises(NotImplementedError, match="unarmed"):
        await sink.write(b"\xee\xbb")
    await sink.close()
