"""Listen loop publishes observations from ATMOSNET frames."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from pyatmos_serial.errors import ProtocolError
from pyatmos_serial.feed import AtmosSerialFeed, ObservationUpdate
from pyatmos_serial.port import ReplaySource

FIXTURES = Path(__file__).parent / "fixtures"


class _Memory:
    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = list(chunks)
        self.closed = False

    async def read(self, max_bytes: int) -> bytes:
        del max_bytes
        if not self._chunks:
            await asyncio.sleep(3600)
            return b""
        return self._chunks.pop(0)

    async def close(self) -> None:
        self.closed = True


def test_read_size_must_be_positive() -> None:
    """A zero read would spin."""
    with pytest.raises(ProtocolError, match="read size"):
        AtmosSerialFeed(_Memory([]), read_size=0)


async def test_noise_counts_bytes_without_observations() -> None:
    """Garbage without sync does not invent observations."""
    seen: list[int] = []
    source = _Memory([b"\x10\x20", b"\x30"])
    feed = AtmosSerialFeed(source, on_bytes=seen.append)
    assert await feed.read_once() == 0
    assert await feed.read_once() == 0
    assert feed.bytes_seen == 3
    assert seen == [2, 1]
    assert feed.store.get("outdoor_temp") is None


async def test_replay_publishes_room_observations() -> None:
    """A captured room C0 frame yields room_temp / humidity."""
    raw = (FIXTURES / "wg_c0_room1.bin").read_bytes()
    source = ReplaySource(raw, chunk_size=64)
    feed = AtmosSerialFeed(source)
    found: list[ObservationUpdate] = []

    async def collect() -> None:
        async for update in feed.bus.subscribe():
            found.append(update)
            if any(item.observation.key == "room_temp" for item in found):
                return

    collector = asyncio.create_task(collect())
    await asyncio.sleep(0)
    for _ in range(8):
        await feed.read_once()
        if collector.done():
            break
    await asyncio.wait_for(collector, timeout=1)
    room = feed.store.get("room_temp", 1)
    assert room is not None
    assert room.value == pytest.approx(17.4)


async def test_listen_task_stops_cleanly() -> None:
    """The loop can be cancelled and the source closed."""
    source = _Memory([b"\xaa", b"\xbb"])
    feed = AtmosSerialFeed(source)
    task = feed.start()
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    assert feed.bytes_seen == 2
    assert not task.done()
    await feed.stop()
    assert source.closed
    assert task.cancelled() or task.done()
