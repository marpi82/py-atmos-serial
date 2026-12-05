"""Push feed for a passive RS485 listen."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncGenerator, Callable
from contextlib import suppress
from dataclasses import dataclass
from typing import Protocol

from pyatmos_serial.errors import ProtocolError
from pyatmos_serial.protocol.constants import DEFAULT_EVENT_QUEUE_SIZE
from pyatmos_serial.protocol.frame import AtmosnetFrame, FrameParser
from pyatmos_serial.telemetry.circuits import CircuitStore
from pyatmos_serial.telemetry.observation import Observation, ObservationBatch
from pyatmos_serial.telemetry.pipeline import TelemetryPipeline

logger = logging.getLogger(__name__)


async def _await_cancelled(task: asyncio.Task[None]) -> None:
    """Wait for a cancelled task without ``contextlib.suppress``."""
    try:
        await task
    except asyncio.CancelledError:
        return


class ByteSource(Protocol):
    """The read call :class:`AtmosSerialFeed` needs from a port."""

    async def read(self, max_bytes: int) -> bytes:
        """Return the next chunk. Empty bytes mean the read timed out."""

    async def close(self) -> None:
        """Release the source. Safe to call more than once."""


@dataclass(frozen=True)
class ObservationUpdate:
    """One observation published on the feed bus.

    Attributes:
        observation: Decoded value.
        seq: Monotonic publish sequence assigned by :class:`EventBus`.
    """

    observation: Observation
    seq: int = 0


class EventBus:
    """Multicast bus for :class:`ObservationUpdate`."""

    def __init__(self, *, queue_size: int = DEFAULT_EVENT_QUEUE_SIZE) -> None:
        """Create an empty subscriber list.

        Args:
            queue_size: Per-subscriber queue capacity. When full, the oldest
                pending update is dropped so a slow consumer cannot grow memory
                without bound.
        """
        if queue_size <= 0:
            raise ProtocolError("event queue size must be positive")
        self._subs: list[asyncio.Queue[ObservationUpdate]] = []
        self._seq = 0
        self._lock = asyncio.Lock()
        self._queue_size = queue_size

    async def publish(self, observation: Observation) -> None:
        """Publish ``observation`` to every current subscriber.

        Args:
            observation: The decoded value to broadcast.
        """
        async with self._lock:
            event = ObservationUpdate(observation=observation, seq=self._seq)
            self._seq += 1
            targets = tuple(self._subs)
        for queue in targets:
            if queue.full():
                with suppress(asyncio.QueueEmpty):
                    queue.get_nowait()
            await queue.put(event)

    async def subscribe(self) -> AsyncGenerator[ObservationUpdate]:
        """Yield later updates until the consumer is cancelled.

        Yields:
            Observation changes published after this call.
        """
        queue: asyncio.Queue[ObservationUpdate] = asyncio.Queue(maxsize=self._queue_size)
        async with self._lock:
            self._subs.append(queue)
        try:
            while True:
                yield await queue.get()
        finally:
            async with self._lock:
                with suppress(ValueError):
                    self._subs.remove(queue)


class ValueStore:
    """Latest observation per ``(key, channel)``."""

    def __init__(self) -> None:
        """Start with an empty map."""
        self._values: dict[tuple[str, int | None], Observation] = {}

    def upsert(self, observation: Observation) -> bool:
        """Store ``observation`` and report whether the engineering value changed.

        The latest sample (including timestamp) is always retained so callers can
        refresh freshness even when the value is unchanged.

        Args:
            observation: Decoded sample.

        Returns:
            ``True`` when the stored engineering value changed.
        """
        key = (observation.key, observation.channel)
        previous = self._values.get(key)
        changed = previous is None or previous.value != observation.value
        self._values[key] = observation
        return changed

    def get(self, key: str, channel: int | None = None) -> Observation | None:
        """Return the last observation for ``key`` / ``channel``."""
        return self._values.get((key, channel))


class AtmosSerialFeed:
    """Listen on a byte source, parse ATMOSNET, and publish observations.

    Topology-agnostic: missing WG1000 or panels yields fewer observations, not
    a protocol failure.

    Args:
        source: Open byte source. This object does not open the port.
        read_size: Maximum bytes requested from each read.
        on_bytes: Called with the size of each non-empty chunk.
        pipeline: Optional telemetry pipeline (tests / custom decoders).
    """

    def __init__(
        self,
        source: ByteSource,
        *,
        read_size: int = 256,
        on_bytes: Callable[[int], None] | None = None,
        pipeline: TelemetryPipeline | None = None,
    ) -> None:
        """Store the source. Nothing is read until :meth:`read_once` or :meth:`start`."""
        if read_size <= 0:
            raise ProtocolError("read size must be positive")
        self._source = source
        self._read_size = read_size
        self._on_bytes = on_bytes
        self._parser = FrameParser()
        self._pipeline = pipeline if pipeline is not None else TelemetryPipeline()
        self._task: asyncio.Task[None] | None = None
        self.bytes_seen = 0
        self.bus = EventBus()
        self.store = ValueStore()
        self.circuits = CircuitStore()
        self.last_batches: list[ObservationBatch] = []

    @property
    def pipeline(self) -> TelemetryPipeline:
        """Return the telemetry pipeline (peers, unknown payloads)."""
        return self._pipeline

    async def read_once(self) -> int:
        """Read one chunk, parse frames, and publish observation changes.

        Returns:
            How many observation updates were published.
        """
        chunk = await self._source.read(self._read_size)
        if not chunk:
            return 0
        self.bytes_seen += len(chunk)
        if self._on_bytes is not None:
            self._on_bytes(len(chunk))
        frames = self._parser.feed(chunk)
        return await self._handle_frames(frames)

    def start(self) -> asyncio.Task[None]:
        """Start the listen loop as a task.

        Returns:
            The running task. A second call returns the same task.
        """
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._loop(), name="atmos-serial-feed")
        return self._task

    async def stop(self) -> None:
        """Cancel the listen loop and close the source.

        The source is always closed, even when the background task already
        failed; any task exception is re-raised after close.
        """
        task = self._task
        self._task = None
        error: BaseException | None = None
        try:
            if task is not None:
                if not task.done():
                    task.cancel()
                    await _await_cancelled(task)
                elif not task.cancelled():
                    error = task.exception()
        finally:
            await self._source.close()
        if error is not None:
            raise error

    async def _handle_frames(self, frames: tuple[AtmosnetFrame, ...]) -> int:
        published = 0
        now = time.monotonic()
        for frame in frames:
            batch = self._pipeline.decode(frame, now=now)
            self.last_batches.append(batch)
            if len(self.last_batches) > 32:
                del self.last_batches[:-32]
            for observation in batch.observations:
                # Always publish: Home Assistant freshness must advance even when
                # the engineering value is unchanged on a quiet bus.
                self.store.upsert(observation)
                self.circuits.apply(observation)
                await self.bus.publish(observation)
                published += 1
        return published

    async def _loop(self) -> None:
        try:
            while True:
                await self.read_once()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("RS485 listen failed")
            raise
