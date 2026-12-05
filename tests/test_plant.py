"""Plant product state: Ox + DHW circuits and plant sensors."""

from __future__ import annotations

from pathlib import Path

import pytest

from pyatmos_serial.feed import AtmosSerialFeed
from pyatmos_serial.port import ReplaySource
from pyatmos_serial.protocol.constants import ADDR_C0_REPLY
from pyatmos_serial.protocol.frame import decode_frame
from pyatmos_serial.telemetry.circuits import (
    CIRCUIT_DHW,
    CIRCUIT_MAX,
    CIRCUIT_MIN,
    CIRCUIT_OX_MAX,
    CircuitState,
)
from pyatmos_serial.telemetry.observation import Observation
from pyatmos_serial.telemetry.pipeline import TelemetryPipeline
from pyatmos_serial.telemetry.plant import Plant, PlantSnapshot

FIXTURES = Path(__file__).parent / "fixtures"


def test_plant_merges_ox_room_fields() -> None:
    """Room observations for channel 1 accumulate into O1 under Plant."""
    plant = Plant()
    assert plant.apply(Observation("rtc", {"hour": 1})) is None
    assert plant.apply(Observation("room_temp", 17.4, channel=1, ts=10.0)) == CircuitState(
        circuit=1,
        kind="ox",
        room_temp=17.4,
        updated_at=10.0,
    )
    assert plant.apply(Observation("room_humidity", 31.5, channel=1, ts=11.0)) == CircuitState(
        circuit=1,
        kind="ox",
        room_temp=17.4,
        room_humidity=31.5,
        updated_at=11.0,
    )
    assert plant.apply(Observation("comfort_setpoint", 21.0, channel=1, ts=12.0)) == CircuitState(
        circuit=1,
        kind="ox",
        room_temp=17.4,
        room_humidity=31.5,
        comfort_setpoint=21.0,
        updated_at=12.0,
    )
    assert plant.apply(Observation("reduced_setpoint", 21.5, channel=1, ts=13.0)) == CircuitState(
        circuit=1,
        kind="ox",
        room_temp=17.4,
        room_humidity=31.5,
        comfort_setpoint=21.0,
        reduced_setpoint=21.5,
        updated_at=13.0,
    )
    assert plant.circuit(1) is not None
    assert plant.circuit(2) is None


def test_plant_ignores_out_of_range_channel() -> None:
    """Only homepage circuit channels 1..5 update Plant circuits."""
    plant = Plant()
    assert plant.apply(Observation("room_temp", 20.0, channel=0)) is None
    assert plant.apply(Observation("room_temp", 20.0, channel=CIRCUIT_MAX + 1)) is None
    assert plant.apply(Observation("room_temp", 20.0, channel=None)) is None
    assert plant.circuits() == ()


def test_plant_keeps_ox_independent() -> None:
    """O1 and O2 do not overwrite each other."""
    plant = Plant()
    plant.apply(Observation("room_temp", 17.0, channel=CIRCUIT_MIN, ts=1.0))
    plant.apply(Observation("room_temp", 18.0, channel=2, ts=2.0))
    assert plant.circuit(1) == CircuitState(circuit=1, kind="ox", room_temp=17.0, updated_at=1.0)
    assert plant.circuit(2) == CircuitState(circuit=2, kind="ox", room_temp=18.0, updated_at=2.0)
    assert [item.circuit for item in plant.circuits()] == [1, 2]


def test_plant_advances_freshness_without_value_change() -> None:
    """Repeated identical samples still refresh updated_at."""
    plant = Plant()
    plant.apply(Observation("room_temp", 17.4, channel=1, ts=1.0))
    again = plant.apply(Observation("room_temp", 17.4, channel=1, ts=2.0))
    assert again == CircuitState(circuit=1, kind="ox", room_temp=17.4, updated_at=2.0)


@pytest.mark.parametrize("bad", [None, True, "x"])
def test_plant_skips_non_float_climate_values(bad: object) -> None:
    """Unusable values refresh freshness but do not wipe a prior float."""
    plant = Plant()
    plant.apply(Observation("room_temp", 17.4, channel=1, ts=1.0))
    updated = plant.apply(Observation("room_temp", bad, channel=1, ts=2.0))
    assert updated == CircuitState(circuit=1, kind="ox", room_temp=17.4, updated_at=2.0)


def test_plant_sensors_outdoor_and_boiler() -> None:
    """Outdoor and boiler temps land on Plant, not as circuits."""
    plant = Plant()
    snap = plant.apply(Observation("outdoor_temp", -5.5, ts=1.0))
    assert snap == PlantSnapshot(outdoor_temp=-5.5, updated_at=1.0)
    snap = plant.apply(Observation("boiler_temp", 45.0, ts=2.0))
    assert snap == PlantSnapshot(outdoor_temp=-5.5, boiler_temp=45.0, updated_at=2.0)
    assert plant.circuit(CIRCUIT_DHW) is None
    assert plant.outdoor_temp == pytest.approx(-5.5)
    assert plant.boiler_temp == pytest.approx(45.0)
    assert plant.sensors_updated_at == pytest.approx(2.0)
    assert plant.sensors() == snap


def test_plant_sensor_bad_value_keeps_prior() -> None:
    """Non-float plant sensor samples refresh freshness only."""
    plant = Plant()
    plant.apply(Observation("outdoor_temp", 1.0, ts=1.0))
    plant.apply(Observation("outdoor_temp", None, ts=2.0))
    assert plant.outdoor_temp == pytest.approx(1.0)
    assert plant.sensors_updated_at == pytest.approx(2.0)


def test_dhw_temp_and_comfort_map_to_circuit_five() -> None:
    """DHW tank temp and channel-5 comfort reduce into kind=dhw circuit."""
    plant = Plant()
    plant.apply(Observation("dhw_temp", 58.9, ts=1.0))
    plant.apply(Observation("comfort_setpoint", 50.0, channel=CIRCUIT_DHW, ts=2.0))
    plant.apply(Observation("boiler_temp", 45.0, ts=3.0))
    dhw = plant.circuit(CIRCUIT_DHW)
    assert dhw == CircuitState(
        circuit=CIRCUIT_DHW,
        kind="dhw",
        room_temp=58.9,
        comfort_setpoint=50.0,
        updated_at=2.0,
    )
    assert dhw.reduced_setpoint is None
    assert plant.boiler_temp == pytest.approx(45.0)


async def test_feed_plant_from_room_fixture() -> None:
    """AtmosSerialFeed.plant tracks O1 from a captured WG room frame."""
    raw = (FIXTURES / "wg_c0_room1.bin").read_bytes()
    feed = AtmosSerialFeed(ReplaySource(raw))
    await feed.read_once()
    state = feed.plant.circuit(1)
    assert state is not None
    assert state.circuit == 1
    assert state.kind == "ox"
    assert state.room_temp == pytest.approx(17.4)
    assert state.room_humidity == pytest.approx(31.5)
    assert state.comfort_setpoint == pytest.approx(21.0)
    assert state.reduced_setpoint == pytest.approx(21.5)
    await feed.stop()


def test_pipeline_rooms_fixture_fills_dhw_and_boiler() -> None:
    """wg_c0_rooms.bin drives DHW circuit 5 and plant boiler_temp."""
    pipeline = TelemetryPipeline()
    plant = Plant()
    batch = pipeline.decode(decode_frame((FIXTURES / "wg_c0_rooms.bin").read_bytes()))
    for observation in batch.observations:
        plant.apply(observation)
    dhw = plant.circuit(CIRCUIT_DHW)
    assert dhw is not None
    assert dhw.kind == "dhw"
    assert dhw.room_temp == pytest.approx(58.9)
    assert dhw.comfort_setpoint == pytest.approx(50.0)
    assert dhw.reduced_setpoint is None
    assert plant.boiler_temp == pytest.approx(45.0)


def test_ffc0ff_inferred_channel_excluded_from_plant_circuits() -> None:
    """Lab-inferred FFC0FF channels must not reduce into Plant circuits."""
    pipeline = TelemetryPipeline()
    plant = Plant()
    batch = pipeline.decode(decode_frame((FIXTURES / "type2_ack.bin").read_bytes()))
    assert batch.frame_address == ADDR_C0_REPLY
    assert all(obs.raw_fields.get("ox_inferred") for obs in batch.observations)
    for observation in batch.observations:
        assert plant.apply(observation) is None
    assert plant.circuits() == ()


def test_inferred_reply_does_not_pollute_wg_ox_state() -> None:
    """Remap risk: inferred reply channel must not overwrite trusted WG Ox."""
    pipeline = TelemetryPipeline()
    plant = Plant()
    wg = pipeline.decode(decode_frame((FIXTURES / "wg_c0_room1.bin").read_bytes()))
    for observation in wg.observations:
        plant.apply(observation)
    before = plant.circuit(1)
    assert before is not None
    assert before.room_temp == pytest.approx(17.4)

    reply = pipeline.decode(decode_frame((FIXTURES / "type2_ack.bin").read_bytes()))
    for observation in reply.observations:
        polluted = Observation(
            key=observation.key,
            value=99.0,
            unit=observation.unit,
            channel=1,
            source_address=observation.source_address,
            ts=observation.ts + 10.0,
            raw_fields=dict(observation.raw_fields),
        )
        assert plant.apply(polluted) is None

    assert plant.circuit(1) == before


def test_circuit_constants() -> None:
    """Homepage index constants stay aligned with Ox + DHW."""
    assert CIRCUIT_MIN == 1
    assert CIRCUIT_OX_MAX == 4
    assert CIRCUIT_DHW == 5
    assert CIRCUIT_MAX == 5


def test_circuit_state_coerces_kind_from_index() -> None:
    """Constructing circuit=5 never leaves kind=ox."""
    assert CircuitState(circuit=CIRCUIT_DHW).kind == "dhw"
    assert CircuitState(circuit=1, kind="dhw").kind == "ox"


def test_circuit_state_positional_climate_fields_unchanged() -> None:
    """Kind is keyword-only so CircuitState(1, 17.4, 31.5) keeps climate meaning."""
    state = CircuitState(1, 17.4, 31.5)
    assert state.circuit == 1
    assert state.room_temp == pytest.approx(17.4)
    assert state.room_humidity == pytest.approx(31.5)
    assert state.kind == "ox"
