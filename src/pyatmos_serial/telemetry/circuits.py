"""Homepage circuit snapshots (ACD Ox and DHW) owned by :class:`~pyatmos_serial.telemetry.plant.Plant`."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, Literal

from pyatmos_serial.telemetry.observation import Observation

CircuitKind = Literal["ox", "dhw"]

# ACD O1..O4; DHW/TUV/CWU is homepage slot 5 (tag2 sub 5 / WG TUV).
CIRCUIT_MIN = 1
CIRCUIT_OX_MAX = 4
CIRCUIT_DHW = 5
CIRCUIT_MAX = CIRCUIT_DHW

_CLIMATE_FIELDS: frozenset[str] = frozenset(
    {
        "room_temp",
        "room_humidity",
        "comfort_setpoint",
        "reduced_setpoint",
    }
)


@dataclass(frozen=True)
class CircuitState:
    """Latest climate snapshot for one homepage circuit inside a plant.

    Positional fields stay ``circuit``, then climate values (same order as the
    former Ox-only snapshot). ``kind`` is keyword-only and always coerced from
    ``circuit``.

    Attributes:
        circuit: ``1…4`` = ACD ``O1…O4``; ``5`` = DHW/TUV/CWU. Not a peer
            address and not a site label.
        room_temp: Current temperature in °C (room for Ox; tank for DHW).
        room_humidity: Relative humidity in % when observed (usually Ox only).
        comfort_setpoint: Comfort setpoint in °C when observed.
        reduced_setpoint: Reduced / eco setpoint in °C when observed.
        updated_at: Monotonic timestamp of the last applied climate sample.
        kind: Always derived from ``circuit`` (``ox`` or ``dhw``).
    """

    circuit: int
    room_temp: float | None = None
    room_humidity: float | None = None
    comfort_setpoint: float | None = None
    reduced_setpoint: float | None = None
    updated_at: float | None = None
    kind: CircuitKind = field(default="ox", kw_only=True)

    def __post_init__(self) -> None:
        """Coerce ``kind`` to match ``circuit`` (avoids ``circuit=5, kind=ox``)."""
        expected = circuit_kind(self.circuit)
        if self.kind != expected:
            object.__setattr__(self, "kind", expected)


def circuit_kind(circuit: int) -> CircuitKind:
    """Return ``ox`` or ``dhw`` for a homepage circuit index."""
    if circuit == CIRCUIT_DHW:
        return "dhw"
    return "ox"


def empty_circuit(circuit: int) -> CircuitState:
    """Build an empty :class:`CircuitState` for ``circuit``."""
    return CircuitState(circuit=circuit, kind=circuit_kind(circuit))


def _merge_climate_field(state: CircuitState, observation: Observation) -> CircuitState:
    """Merge one climate observation into ``state`` (freshness always advances)."""
    updates: dict[str, Any] = {"updated_at": observation.ts}
    value = _as_optional_float(observation.value)
    field = _climate_attr(observation)
    if field is not None and value is not None:
        updates[field] = value
    return replace(state, **updates)


def _as_optional_float(value: Any) -> float | None:
    """Return a float engineering value, or ``None`` when the sample is unusable."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    return None


def _climate_attr(observation: Observation) -> str | None:
    if observation.key == "dhw_temp":
        return "room_temp"
    if observation.key in _CLIMATE_FIELDS:
        return observation.key
    return None


def _is_climate_observation(observation: Observation) -> bool:
    """True when ``observation`` carries homepage climate for Ox or DHW."""
    return _climate_attr(observation) is not None
