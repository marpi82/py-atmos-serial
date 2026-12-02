"""Run payload decoders over validated frames."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from pyatmos_serial.protocol.frame import AtmosnetFrame
from pyatmos_serial.telemetry.decoders import DEFAULT_DECODERS
from pyatmos_serial.telemetry.observation import ObservationBatch
from pyatmos_serial.telemetry.peers import PeerInventory

Decoder = Callable[..., ObservationBatch | None]


@dataclass
class TelemetryPipeline:
    """Apply an ordered list of decoders; collect unknown payloads.

    Missing peers or unmatched families are not errors. An unmatched frame
    is recorded for diagnostics via :attr:`unknown_payloads`.
    """

    decoders: Sequence[Decoder] = DEFAULT_DECODERS
    peers: PeerInventory = field(default_factory=PeerInventory)
    unknown_payloads: list[dict[str, object]] = field(default_factory=list)
    _unknown_limit: int = 64

    def decode(self, frame: AtmosnetFrame, *, now: float | None = None) -> ObservationBatch:
        """Decode ``frame`` and update peer inventory.

        Args:
            frame: Validated ATMOSNET frame.
            now: Monotonic timestamp.
        """
        self.peers.note_frame(frame, now=now)
        for decoder in self.decoders:
            batch = decoder(frame, now=now)
            if batch is None:
                continue
            for observation in batch.observations:
                if observation.key == "device_identify" and isinstance(observation.value, str):
                    # Identify replies use a shared response address; keep the string on inventory.
                    self.peers.note_identify(frame.address, observation.value, now=now)
            return batch
        self._note_unknown(frame)
        return ObservationBatch(
            frame_address=frame.address,
            frame_kind=frame.kind,
            observations=(),
            unknown=True,
        )

    def _note_unknown(self, frame: AtmosnetFrame) -> None:
        if len(self.unknown_payloads) >= self._unknown_limit:
            return
        self.unknown_payloads.append(
            {
                "address": f"{frame.address:06X}",
                "kind": frame.kind,
                "payload_hex": frame.payload.hex(),
                "payload_length": len(frame.payload),
            }
        )
