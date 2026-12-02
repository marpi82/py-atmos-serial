"""Run payload decoders over validated frames."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from pyatmos_serial.protocol.constants import ADDR_DISPLAY, DISPLAY_PREFIX, KIND_TYPE1
from pyatmos_serial.protocol.frame import AtmosnetFrame
from pyatmos_serial.telemetry.decoders import DEFAULT_DECODERS
from pyatmos_serial.telemetry.decoders.display import decode_display, decode_display_payloads
from pyatmos_serial.telemetry.observation import Observation, ObservationBatch
from pyatmos_serial.telemetry.peers import PeerInventory

Decoder = Callable[..., ObservationBatch | None]

_DISPLAY_WINDOW = 12


@dataclass
class TelemetryPipeline:
    """Apply an ordered list of decoders; collect unknown payloads.

    Missing peers or unmatched families are not errors. An unmatched frame
    is recorded for diagnostics via :attr:`unknown_payloads`.

    Consecutive display / info pages on ``000010`` are buffered and decoded
    together so caption lines that straddle transport frames still surface.
    """

    decoders: Sequence[Decoder] = DEFAULT_DECODERS
    peers: PeerInventory = field(default_factory=PeerInventory)
    unknown_payloads: list[dict[str, object]] = field(default_factory=list)
    _unknown_limit: int = 64
    _display_payloads: list[bytes] = field(default_factory=list)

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
        # Built-in multi-frame display window only when no injected decoder claimed the frame.
        if frame.kind == KIND_TYPE1 and frame.address == ADDR_DISPLAY and frame.payload.startswith(DISPLAY_PREFIX):
            return self._decode_display_window(frame, now=now)
        self._note_unknown(frame)
        return ObservationBatch(
            frame_address=frame.address,
            frame_kind=frame.kind,
            observations=(),
            unknown=True,
        )

    def _decode_display_window(self, frame: AtmosnetFrame, *, now: float | None) -> ObservationBatch:
        previous = list(self._display_payloads)
        self._display_payloads.append(frame.payload)
        if len(self._display_payloads) > _DISPLAY_WINDOW:
            del self._display_payloads[:-_DISPLAY_WINDOW]
        latest: dict[tuple[str, int | None], Observation] = {}
        # Structured pin / function codes from the current page only.
        per_frame = decode_display(frame, now=now)
        if per_frame is not None:
            for observation in per_frame.observations:
                latest[(observation.key, observation.channel)] = observation
        # Caption scan: emit lines present on this page, newly completed by joining
        # with prior pages, or whose value changed through reassembly — never
        # republish untouched cached captions with a fresh timestamp.
        prior_values = {
            (observation.key, observation.channel): observation.value
            for observation in decode_display_payloads(
                previous,
                source_address=frame.address,
                now=now,
            )
        }
        current_keys = {
            (observation.key, observation.channel)
            for observation in decode_display_payloads(
                [frame.payload],
                source_address=frame.address,
                now=now,
            )
        }
        for observation in decode_display_payloads(
            self._display_payloads,
            source_address=frame.address,
            now=now,
        ):
            key = (observation.key, observation.channel)
            if key in current_keys or key not in prior_values or prior_values[key] != observation.value:
                latest[key] = observation
        return ObservationBatch(
            frame_address=frame.address,
            frame_kind=frame.kind,
            observations=tuple(latest.values()),
            unknown=False,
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
