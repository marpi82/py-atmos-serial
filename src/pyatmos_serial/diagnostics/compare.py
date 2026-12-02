"""Compare two capture sessions for RE workflows."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from pyatmos_serial.protocol.frame import AtmosnetFrame


@dataclass(frozen=True)
class SessionSnapshot:
    """Lightweight view of addresses and payload families in a session."""

    addresses: frozenset[int]
    kinds: frozenset[int]
    payload_prefixes: frozenset[str]
    address_counts: dict[str, int]


@dataclass(frozen=True)
class SessionCompare:
    """Differences between two :class:`SessionSnapshot` values."""

    only_in_a: frozenset[int]
    only_in_b: frozenset[int]
    shared_addresses: frozenset[int]
    prefixes_only_in_a: frozenset[str]
    prefixes_only_in_b: frozenset[str]

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-friendly dict."""
        return {
            "only_in_a": sorted(f"{item:06X}" for item in self.only_in_a),
            "only_in_b": sorted(f"{item:06X}" for item in self.only_in_b),
            "shared_addresses": sorted(f"{item:06X}" for item in self.shared_addresses),
            "prefixes_only_in_a": sorted(self.prefixes_only_in_a),
            "prefixes_only_in_b": sorted(self.prefixes_only_in_b),
        }


def snapshot_session(frames: Iterable[AtmosnetFrame], *, prefix_len: int = 4) -> SessionSnapshot:
    """Build a :class:`SessionSnapshot` from ``frames``.

    Args:
        frames: Validated frames from one capture or live window.
        prefix_len: How many payload bytes to keep as a family key.
    """
    addresses: set[int] = set()
    kinds: set[int] = set()
    prefixes: set[str] = set()
    counts: Counter[int] = Counter()
    for frame in frames:
        addresses.add(frame.address)
        kinds.add(frame.kind)
        counts[frame.address] += 1
        if frame.payload:
            prefixes.add(frame.payload[:prefix_len].hex())
    return SessionSnapshot(
        addresses=frozenset(addresses),
        kinds=frozenset(kinds),
        payload_prefixes=frozenset(prefixes),
        address_counts={f"{address:06X}": count for address, count in sorted(counts.items())},
    )


def compare_sessions(a: SessionSnapshot, b: SessionSnapshot) -> SessionCompare:
    """Diff two session snapshots (for example with/without a panel).

    Args:
        a: First capture.
        b: Second capture.
    """
    return SessionCompare(
        only_in_a=a.addresses - b.addresses,
        only_in_b=b.addresses - a.addresses,
        shared_addresses=a.addresses & b.addresses,
        prefixes_only_in_a=a.payload_prefixes - b.payload_prefixes,
        prefixes_only_in_b=b.payload_prefixes - a.payload_prefixes,
    )
