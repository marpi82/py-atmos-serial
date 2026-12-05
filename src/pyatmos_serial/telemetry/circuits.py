"""ACD Ox circuit state reduced from room observations."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from pyatmos_serial.telemetry.observation import Observation

# ACD O1..O4 — public circuit index matches tag2 sub / Observation.channel.
CIRCUIT_MIN = 1
CIRCUIT_MAX = 4

# Observation.key → CircuitState field (names match today).
_ROOM_FIELDS: frozenset[str] = frozenset(
    {
        "room_temp",
        "room_humidity",
        "comfort_setpoint",
        "reduced_setpoint",
    }
)


@dataclass(frozen=True)
class CircuitState:
    """Latest room-climate snapshot for one ACD Ox circuit.

    Attributes:
        circuit: ACD index ``1…4`` (``O1…O4``). Not a peer address and not a
            site label.
        room_temp: Room temperature in °C when observed.
        room_humidity: Room relative humidity in % when observed.
        comfort_setpoint: Comfort setpoint in °C when observed.
        reduced_setpoint: Reduced / eco setpoint in °C when observed.
        updated_at: Monotonic timestamp of the last applied room observation.
    """

    circuit: int
    room_temp: float | None = None
    room_humidity: float | None = None
    comfort_setpoint: float | None = None
    reduced_setpoint: float | None = None
    updated_at: float | None = None


class CircuitStore:
    """Reduce channel-scoped room observations into per-Ox :class:`CircuitState`.

    Bus-backed and lazy: an Ox appears after the first matching sample, not as a
    full ACD inventory. Non-room keys, channels outside ``1…4``, and observations
    marked ``raw_fields["ox_inferred"]`` (compact ``FFC0FF`` replies with a
    lab peer→channel heuristic) are ignored. Site labels and peer binding are
    not stored here.
    """

    def __init__(self) -> None:
        """Start with no circuits touched yet."""
        self._states: dict[int, CircuitState] = {}

    def apply(self, observation: Observation) -> CircuitState | None:
        """Apply one observation and return the updated circuit when relevant.

        Freshness (``updated_at``) advances even when the engineering value is
        unchanged. Non-float values leave the previous field intact but still
        refresh ``updated_at``. Circuits are created on first matching sample.

        Args:
            observation: Decoded sample from the telemetry pipeline.

        Returns:
            The new :class:`CircuitState` when ``observation`` maps to Ox, else
            ``None``.
        """
        circuit = _circuit_from_observation(observation)
        if circuit is None:
            return None
        previous = self._states.get(circuit) or CircuitState(circuit=circuit)
        updated = _merge_room_field(previous, observation)
        self._states[circuit] = updated
        return updated

    def get(self, circuit: int) -> CircuitState | None:
        """Return the last state for ``circuit``, or ``None`` if never seen."""
        return self._states.get(circuit)

    def circuits(self) -> tuple[CircuitState, ...]:
        """Return known circuits ordered by Ox index."""
        return tuple(self._states[idx] for idx in sorted(self._states))


def _circuit_from_observation(observation: Observation) -> int | None:
    if observation.key not in _ROOM_FIELDS:
        return None
    if observation.raw_fields.get("ox_inferred"):
        # Compact FFC0FF replies stamp channel from reply shape (lab heuristic),
        # not from a decoded Ox index — do not merge into CircuitState.
        return None
    channel = observation.channel
    if channel is None or not (CIRCUIT_MIN <= channel <= CIRCUIT_MAX):
        return None
    return channel


def _merge_room_field(state: CircuitState, observation: Observation) -> CircuitState:
    updates: dict[str, Any] = {"updated_at": observation.ts}
    value = _as_optional_float(observation.value)
    if value is not None:
        updates[observation.key] = value
    return replace(state, **updates)


def _as_optional_float(value: Any) -> float | None:
    """Return a float engineering value, or ``None`` when the sample is unusable."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    return None
