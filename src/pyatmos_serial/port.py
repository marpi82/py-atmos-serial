"""Serial / capture transport for ATMOSNET (RX today; TX sink stub for direction)."""

from __future__ import annotations

import asyncio
from contextlib import suppress
from typing import Protocol, cast

from pydantic import BaseModel, ConfigDict, Field

from pyatmos_serial.errors import NotOpenError, ProtocolError
from pyatmos_serial.protocol.constants import (
    DEFAULT_BAUDRATE,
    DEFAULT_BYTESIZE,
    DEFAULT_PARITY,
    DEFAULT_STOPBITS,
)


class ByteSource(Protocol):
    """Async byte source used by :class:`~pyatmos_serial.feed.AtmosSerialFeed`."""

    async def read(self, max_bytes: int) -> bytes:
        """Return the next chunk. Empty bytes mean the read timed out."""

    async def close(self) -> None:
        """Release the source. Safe to call more than once."""


class ByteSink(Protocol):
    """Async byte sink for a future armed TX path.

    :class:`~pyatmos_serial.feed.AtmosSerialFeed` does not transmit. Plant /
    operations will write through a sink only after explicit arming and
    capture-backed encode helpers exist.
    """

    async def write(self, data: bytes) -> None:
        """Send ``data`` on the bus (or raise if TX is unavailable)."""

    async def close(self) -> None:
        """Release the sink. Safe to call more than once."""


class UnarmedByteSink:
    """Placeholder :class:`ByteSink` that refuses every write.

    Use this (or omit a sink) until ATMOSNET TX is implemented and armed.
    """

    async def write(self, data: bytes) -> None:
        """Refuse TX.

        Args:
            data: Payload that would have been transmitted.

        Raises:
            NotImplementedError: Always — TX is not armed in this release.
        """
        del data
        raise NotImplementedError("ATMOSNET transmit is not implemented; TX stays unarmed")

    async def close(self) -> None:
        """No-op close for the unarmed placeholder."""
        return


class _OpenedPort(Protocol):
    """The slice of ``serial.Serial`` this source uses."""

    def read(self, size: int = 1) -> bytes:
        """Read up to ``size`` bytes."""

    def close(self) -> None:
        """Close the port."""


class SerialSettings(BaseModel):
    """How to open the adapter.

    Defaults match the observed ATMOSNET profile ``57600 8E1``. Override when
    the installation differs.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    port: str = Field(min_length=1)
    baudrate: int = Field(default=DEFAULT_BAUDRATE, gt=0)
    bytesize: int = Field(default=DEFAULT_BYTESIZE, ge=5, le=8)
    parity: str = Field(default=DEFAULT_PARITY, pattern="^[NEOMS]$")
    stopbits: int = Field(default=DEFAULT_STOPBITS, ge=1, le=2)
    timeout: float = Field(default=1.0, gt=0)


class SerialPortSource:
    """Blocking pyserial port wrapped in ``asyncio.to_thread``."""

    def __init__(self, settings: SerialSettings) -> None:
        """Store settings. The port stays closed until :meth:`open`."""
        self._settings = settings
        self._port: _OpenedPort | None = None

    async def open(self) -> None:
        """Open the port. A second call does nothing."""
        if self._port is not None:
            return
        self._port = await asyncio.to_thread(_open_port, self._settings)

    async def read(self, max_bytes: int) -> bytes:
        """Read up to ``max_bytes``. Empty bytes mean the timeout elapsed.

        Args:
            max_bytes: Maximum number of bytes to return.

        Raises:
            NotOpenError: :meth:`open` has not been called.
            ProtocolError: ``max_bytes`` is not positive.
        """
        port = self._port
        if port is None:
            raise NotOpenError("serial port is not open")
        if max_bytes <= 0:
            raise ProtocolError("read size must be positive")
        return await asyncio.to_thread(port.read, max_bytes)

    async def close(self) -> None:
        """Close the port. Safe to call more than once."""
        port = self._port
        self._port = None
        if port is not None:
            await asyncio.to_thread(port.close)


class ReplaySource:
    """Feed a capture buffer as discrete read chunks (lab / tests).

    After the buffer is exhausted, :meth:`read` waits up to ``idle_timeout``
    (like a serial read timeout) before returning empty bytes. :meth:`close`
    wakes waiters immediately so a background feed loop neither busy-spins nor
    blocks shutdown.
    """

    def __init__(self, data: bytes, *, chunk_size: int = 256, idle_timeout: float = 1.0) -> None:
        """Store ``data`` to be returned across :meth:`read` calls.

        Args:
            data: Capture bytes to replay.
            chunk_size: Maximum bytes returned by one successful read.
            idle_timeout: Seconds to wait at EOF before returning empty bytes.
        """
        if chunk_size <= 0:
            raise ProtocolError("chunk size must be positive")
        if idle_timeout <= 0:
            raise ProtocolError("idle timeout must be positive")
        self._data = data
        self._chunk_size = chunk_size
        self._idle_timeout = idle_timeout
        self._offset = 0
        self._closed = False
        self._wake: asyncio.Event | None = None

    def _ensure_wake(self) -> asyncio.Event:
        if self._wake is None:
            self._wake = asyncio.Event()
        return self._wake

    async def read(self, max_bytes: int) -> bytes:
        """Return the next chunk, or empty bytes when exhausted / closed.

        Args:
            max_bytes: Maximum bytes to return.
        """
        await asyncio.sleep(0)
        if max_bytes <= 0:
            raise ProtocolError("read size must be positive")
        if self._closed:
            return b""
        if self._offset >= len(self._data):
            wake = self._ensure_wake()
            wake.clear()
            with suppress(TimeoutError):
                await asyncio.wait_for(wake.wait(), timeout=self._idle_timeout)
            return b""
        size = min(max_bytes, self._chunk_size, len(self._data) - self._offset)
        chunk = self._data[self._offset : self._offset + size]
        self._offset += size
        return chunk

    async def close(self) -> None:
        """Mark the replay finished and wake any EOF waiters."""
        self._closed = True
        self._ensure_wake().set()


def _open_port(settings: SerialSettings) -> _OpenedPort:
    import serial

    if not settings.port.strip():
        raise ProtocolError("serial port is empty")
    opened = serial.Serial(
        port=settings.port,
        baudrate=settings.baudrate,
        bytesize=settings.bytesize,
        parity=settings.parity,
        stopbits=settings.stopbits,
        timeout=settings.timeout,
    )
    return cast(_OpenedPort, opened)
