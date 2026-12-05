"""Async session wrapper around a passive ATMOSNET listen."""

from __future__ import annotations

from collections.abc import AsyncIterator
from types import TracebackType

from pyatmos_serial.feed import AtmosSerialFeed, ObservationUpdate
from pyatmos_serial.port import ByteSource
from pyatmos_serial.telemetry.peers import PeerInventory
from pyatmos_serial.telemetry.pipeline import TelemetryPipeline


class AtmosSerialSession:
    """Async context manager that owns a listen loop.

    Passive by default. Applications iterate observation updates or inspect
    peers after reading. Transmit remains out of scope for this client path
    until operations are implemented.
    """

    def __init__(self, source: ByteSource, *, pipeline: TelemetryPipeline | None = None) -> None:
        """Create a session over an already-open ``source``."""
        self._feed = AtmosSerialFeed(source, pipeline=pipeline)

    @property
    def feed(self) -> AtmosSerialFeed:
        """Return the underlying feed."""
        return self._feed

    @property
    def bytes_seen(self) -> int:
        """Return how many bytes have been read."""
        return self._feed.bytes_seen

    @property
    def peers(self) -> PeerInventory:
        """Return peer inventory discovered so far."""
        return self._feed.pipeline.peers

    async def __aenter__(self) -> AtmosSerialSession:
        """Start the background listen task."""
        self._feed.start()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """Stop the listen loop and close the source."""
        del exc_type, exc, tb
        await self._feed.stop()

    def observations(self) -> AsyncIterator[ObservationUpdate]:
        """Return an async iterator of observation updates as they are published."""
        return self._feed.bus.subscribe()
