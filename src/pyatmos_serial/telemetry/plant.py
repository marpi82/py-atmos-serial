"""Product installation state: circuits plus plant sensors (RX reduce; TX later)."""

from __future__ import annotations

from dataclasses import dataclass

from pyatmos_serial.telemetry.circuits import (
    CIRCUIT_DHW,
    CIRCUIT_MAX,
    CIRCUIT_MIN,
    CircuitState,
    _as_optional_float,
    _is_climate_observation,
    _merge_climate_field,
    empty_circuit,
)
from pyatmos_serial.telemetry.observation import Observation

_PLANT_SENSORS: frozenset[str] = frozenset({"outdoor_temp", "boiler_temp"})


@dataclass(frozen=True)
class PlantSnapshot:
    """Immutable view of plant-level sensors (not homepage circuits).

    Attributes:
        outdoor_temp: Outdoor / AF temperature in °C when observed.
        boiler_temp: Boiler water / WF temperature in °C when observed.
        updated_at: Monotonic timestamp of the last plant-sensor sample.
    """

    outdoor_temp: float | None = None
    boiler_temp: float | None = None
    updated_at: float | None = None


class Plant:
    """Installation state reduced from RX :class:`Observation` values.

    Homepage circuits (``O1…O4`` and DHW) live *inside* the plant. Plant-level
    sensors (outdoor, boiler water, …) sit beside them. Writes — when added —
    target this object (or a circuit on it), not Observation.

    Bus-backed and lazy: circuits and sensors appear after the first matching
    sample. Observations marked ``raw_fields["ox_inferred"]`` are ignored
    entirely (neither circuits nor plant sensors).
    """

    def __init__(self) -> None:
        """Start with an empty plant."""
        self._circuits: dict[int, CircuitState] = {}
        self._outdoor_temp: float | None = None
        self._boiler_temp: float | None = None
        self._sensors_updated_at: float | None = None

    @property
    def outdoor_temp(self) -> float | None:
        """Latest outdoor temperature in °C, if seen."""
        return self._outdoor_temp

    @property
    def boiler_temp(self) -> float | None:
        """Latest boiler water temperature in °C, if seen."""
        return self._boiler_temp

    @property
    def sensors_updated_at(self) -> float | None:
        """Monotonic time of the last plant-sensor observation."""
        return self._sensors_updated_at

    def sensors(self) -> PlantSnapshot:
        """Return an immutable snapshot of plant-level sensors."""
        return PlantSnapshot(
            outdoor_temp=self._outdoor_temp,
            boiler_temp=self._boiler_temp,
            updated_at=self._sensors_updated_at,
        )

    def apply(self, observation: Observation) -> CircuitState | PlantSnapshot | None:
        """Ingest one RX observation into circuits and/or plant sensors.

        Args:
            observation: Decoded sample from the telemetry pipeline.

        Returns:
            Updated :class:`CircuitState`, :class:`PlantSnapshot`, or ``None``
            when the observation does not map to plant state.
        """
        if observation.raw_fields.get("ox_inferred"):
            return None
        circuit_id = _circuit_id_from_observation(observation)
        if circuit_id is not None:
            previous = self._circuits.get(circuit_id) or empty_circuit(circuit_id)
            updated = _merge_climate_field(previous, observation)
            self._circuits[circuit_id] = updated
            return updated
        if observation.key in _PLANT_SENSORS:
            return self._apply_plant_sensor(observation)
        return None

    def circuit(self, circuit: int) -> CircuitState | None:
        """Return the last state for ``circuit``, or ``None`` if never seen."""
        return self._circuits.get(circuit)

    def circuits(self) -> tuple[CircuitState, ...]:
        """Return known circuits ordered by index (Ox then DHW)."""
        return tuple(self._circuits[idx] for idx in sorted(self._circuits))

    def _apply_plant_sensor(self, observation: Observation) -> PlantSnapshot:
        value = _as_optional_float(observation.value)
        self._sensors_updated_at = observation.ts
        if value is not None:
            if observation.key == "outdoor_temp":
                self._outdoor_temp = value
            else:
                self._boiler_temp = value
        return self.sensors()


def _circuit_id_from_observation(observation: Observation) -> int | None:
    if not _is_climate_observation(observation):
        return None
    if observation.key == "dhw_temp":
        return CIRCUIT_DHW
    channel = observation.channel
    if channel is None or not (CIRCUIT_MIN <= channel <= CIRCUIT_MAX):
        return None
    return channel
