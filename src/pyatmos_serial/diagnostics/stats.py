"""Aggregate counters over ATMOSNET frames."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from pyatmos_serial.protocol.frame import AtmosnetFrame, ParseReport


@dataclass
class BusStats:
    """Counters useful while reverse-engineering or debugging a bus."""

    frames: int = 0
    by_kind: Counter[int] = field(default_factory=Counter)
    by_address: Counter[int] = field(default_factory=Counter)
    by_payload_length: Counter[int] = field(default_factory=Counter)
    discarded_bytes: int = 0
    crc_failures: int = 0

    def note_frame(self, frame: AtmosnetFrame) -> None:
        """Include ``frame`` in the counters."""
        self.frames += 1
        self.by_kind[frame.kind] += 1
        self.by_address[frame.address] += 1
        self.by_payload_length[len(frame.payload)] += 1

    def note_report(self, report: ParseReport) -> None:
        """Merge a :class:`ParseReport` into these counters."""
        self.discarded_bytes += report.discarded_bytes
        self.crc_failures += report.crc_failures
        for frame in report.frames:
            self.note_frame(frame)

    def summary(self) -> dict[str, object]:
        """Return a JSON-friendly summary."""
        return {
            "frames": self.frames,
            "discarded_bytes": self.discarded_bytes,
            "crc_failures": self.crc_failures,
            "by_kind": {f"{kind:X}": count for kind, count in sorted(self.by_kind.items())},
            "by_address": {f"{address:06X}": count for address, count in sorted(self.by_address.items())},
            "by_payload_length": dict(sorted(self.by_payload_length.items())),
        }
