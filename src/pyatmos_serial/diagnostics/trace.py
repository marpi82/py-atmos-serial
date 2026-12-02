"""Human-readable frame traces for debugging."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from pyatmos_serial.protocol.frame import AtmosnetFrame
from pyatmos_serial.telemetry.observation import ObservationBatch
from pyatmos_serial.telemetry.pipeline import TelemetryPipeline


@dataclass(frozen=True)
class FrameTrace:
    """One frame with optional decoded observations."""

    sequence: int
    kind: int
    address: str
    payload_hex: str
    payload_length: int
    decoded_keys: tuple[str, ...]
    unknown: bool
    raw_hex: str | None = None

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-friendly dict."""
        return {
            "sequence": self.sequence,
            "kind": self.kind,
            "address": self.address,
            "payload_hex": self.payload_hex,
            "payload_length": self.payload_length,
            "decoded_keys": list(self.decoded_keys),
            "unknown": self.unknown,
            "raw_hex": self.raw_hex,
        }


def trace_frame(frame: AtmosnetFrame, batch: ObservationBatch | None = None) -> FrameTrace:
    """Build a :class:`FrameTrace` for ``frame``.

    Args:
        frame: Validated frame.
        batch: Optional decoder output.
    """
    keys = tuple(obs.key for obs in batch.observations) if batch is not None else ()
    unknown = True if batch is None else batch.unknown
    return FrameTrace(
        sequence=frame.sequence,
        kind=frame.kind,
        address=f"{frame.address:06X}",
        payload_hex=frame.payload.hex(),
        payload_length=len(frame.payload),
        decoded_keys=keys,
        unknown=unknown,
        raw_hex=frame.raw.hex() if frame.raw is not None else None,
    )


def trace_frames(
    frames: Iterable[AtmosnetFrame],
    *,
    pipeline: TelemetryPipeline | None = None,
    address: int | None = None,
    kind: int | None = None,
    payload_prefix: bytes | None = None,
) -> list[FrameTrace]:
    """Trace frames with optional filters and decoding.

    Args:
        frames: Validated frames.
        pipeline: Decoder pipeline; when omitted only wire fields are traced.
        address: Keep only this address.
        kind: Keep only this kind.
        payload_prefix: Keep frames whose payload starts with these bytes.
    """
    pipe = pipeline
    out: list[FrameTrace] = []
    for frame in frames:
        if address is not None and frame.address != address:
            continue
        if kind is not None and frame.kind != kind:
            continue
        if payload_prefix is not None and not frame.payload.startswith(payload_prefix):
            continue
        batch = pipe.decode(frame) if pipe is not None else None
        out.append(trace_frame(frame, batch))
    return out
