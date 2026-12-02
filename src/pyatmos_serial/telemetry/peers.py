"""Peer discovery from observed ATMOSNET traffic."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from pyatmos_serial.protocol.constants import (
    ADDR_AC22_ARU30,
    ADDR_AC25_ARU10,
    ADDR_DISPLAY,
    ADDR_IDENTIFY_REPLY,
    ADDR_WG1000,
    DEFAULT_PEER_LIMIT,
)
from pyatmos_serial.protocol.frame import AtmosnetFrame

_KNOWN_LABELS: dict[int, str] = {
    ADDR_DISPLAY: "display",
    ADDR_AC22_ARU30: "ac22_aru30",
    ADDR_AC25_ARU10: "ac25_aru10",
    ADDR_WG1000: "wg1000",
    ADDR_IDENTIFY_REPLY: "identify_reply",
}


@dataclass
class PeerInfo:
    """One address seen on the bus.

    Attributes:
        address: 24-bit wire address.
        label: Known role name when mapped, else ``None``.
        frame_count: Number of frames addressed to or from this peer.
        last_seen: Monotonic time of the last sighting.
        identify: ASCII identify string when observed (boot ``08 0B 01`` reply).
    """

    address: int
    label: str | None = None
    frame_count: int = 0
    last_seen: float = 0.0
    identify: str | None = None


@dataclass
class PeerInventory:
    """Topology-agnostic inventory of addresses observed so far."""

    _peers: dict[int, PeerInfo] = field(default_factory=dict)
    max_peers: int = DEFAULT_PEER_LIMIT
    dropped_peers: int = 0

    def note_frame(self, frame: AtmosnetFrame, *, now: float | None = None) -> None:
        """Record that ``frame.address`` was seen.

        Args:
            frame: Validated ATMOSNET frame.
            now: Monotonic timestamp; defaults to ``time.monotonic()``.
        """
        stamp = time.monotonic() if now is None else now
        peer = self._ensure_peer(frame.address)
        if peer is None:
            return
        peer.frame_count += 1
        peer.last_seen = stamp

    def note_identify(self, address: int, text: str, *, now: float | None = None) -> None:
        """Attach an identify string to ``address``.

        Identify replies arrive on the shared ``FF080C`` slot; the originating
        peer is not in that frame. Callers that correlate request/response can
        re-attach the string to the real peer later.

        Args:
            address: Peer address that answered identify (often the reply slot).
            text: ASCII firmware / product string.
            now: Monotonic timestamp.
        """
        stamp = time.monotonic() if now is None else now
        peer = self._ensure_peer(address)
        if peer is None:
            return
        peer.identify = text
        peer.last_seen = stamp
        peer.frame_count = max(peer.frame_count, 1)

    def _ensure_peer(self, address: int) -> PeerInfo | None:
        peer = self._peers.get(address)
        if peer is not None:
            return peer
        if len(self._peers) >= self.max_peers:
            self.dropped_peers += 1
            return None
        peer = PeerInfo(address=address, label=_KNOWN_LABELS.get(address))
        self._peers[address] = peer
        return peer

    def get(self, address: int) -> PeerInfo | None:
        """Return info for ``address``, or ``None`` if never seen."""
        return self._peers.get(address)

    def peers(self) -> tuple[PeerInfo, ...]:
        """Return peers sorted by address."""
        return tuple(sorted(self._peers.values(), key=lambda item: item.address))

    def summary(self) -> list[dict[str, object]]:
        """Return a JSON-friendly summary for diagnostics and CLI."""
        rows: list[dict[str, object]] = []
        for peer in self.peers():
            rows.append(
                {
                    "address": f"{peer.address:06X}",
                    "label": peer.label,
                    "frame_count": peer.frame_count,
                    "identify": peer.identify,
                }
            )
        return rows

    def addresses(self) -> frozenset[int]:
        """Return the set of observed addresses."""
        return frozenset(self._peers)
