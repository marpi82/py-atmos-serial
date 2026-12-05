"""ACD Ox CircuitState reduction."""

from __future__ import annotations

from pathlib import Path

import pytest

from pyatmos_serial.feed import AtmosSerialFeed
from pyatmos_serial.port import ReplaySource
from pyatmos_serial.protocol.constants import ADDR_C0_REPLY
from pyatmos_serial.protocol.frame import decode_frame
from pyatmos_serial.telemetry.circuits import CIRCUIT_MAX, CIRCUIT_MIN, CircuitState, CircuitStore
from pyatmos_serial.telemetry.observation import Observation
from pyatmos_serial.telemetry.pipeline import TelemetryPipeline

FIXTURES = Path(__file__).parent / "fixtures"


def test_circuit_store_merges_ox_room_fields() -> None:
    """Room observations for channel 1 accumulate into O1 CircuitState."""
    store = CircuitStore()
    assert store.apply(Observation("outdoor_temp", 1.0)) is None
    assert store.apply(Observation("room_temp", 17.4, channel=1, ts=10.0)) == CircuitState(
        circuit=1,
        room_temp=17.4,
        updated_at=10.0,
    )
    assert store.apply(Observation("room_humidity", 31.5, channel=1, ts=11.0)) == CircuitState(
        circuit=1,
        room_temp=17.4,
        room_humidity=31.5,
        updated_at=11.0,
    )
    assert store.apply(Observation("comfort_setpoint", 21.0, channel=1, ts=12.0)) == CircuitState(
        circuit=1,
        room_temp=17.4,
        room_humidity=31.5,
        comfort_setpoint=21.0,
        updated_at=12.0,
    )
    assert store.apply(Observation("reduced_setpoint", 21.5, channel=1, ts=13.0)) == CircuitState(
        circuit=1,
        room_temp=17.4,
        room_humidity=31.5,
        comfort_setpoint=21.0,
        reduced_setpoint=21.5,
        updated_at=13.0,
    )
    assert store.get(1) is not None
    assert store.get(2) is None


def test_circuit_store_ignores_out_of_range_channel() -> None:
    """Only ACD O1..O4 channels update the store."""
    store = CircuitStore()
    assert store.apply(Observation("room_temp", 20.0, channel=0)) is None
    assert store.apply(Observation("room_temp", 20.0, channel=CIRCUIT_MAX + 1)) is None
    assert store.apply(Observation("room_temp", 20.0, channel=None)) is None
    assert store.circuits() == ()


def test_circuit_store_keeps_ox_independent() -> None:
    """O1 and O2 do not overwrite each other."""
    store = CircuitStore()
    store.apply(Observation("room_temp", 17.0, channel=CIRCUIT_MIN, ts=1.0))
    store.apply(Observation("room_temp", 18.0, channel=2, ts=2.0))
    assert store.get(1) == CircuitState(circuit=1, room_temp=17.0, updated_at=1.0)
    assert store.get(2) == CircuitState(circuit=2, room_temp=18.0, updated_at=2.0)
    assert [item.circuit for item in store.circuits()] == [1, 2]


def test_circuit_store_advances_freshness_without_value_change() -> None:
    """Repeated identical samples still refresh updated_at."""
    store = CircuitStore()
    store.apply(Observation("room_temp", 17.4, channel=1, ts=1.0))
    again = store.apply(Observation("room_temp", 17.4, channel=1, ts=2.0))
    assert again == CircuitState(circuit=1, room_temp=17.4, updated_at=2.0)


@pytest.mark.parametrize("bad", [None, True, "x"])
def test_circuit_store_skips_non_float_room_values(bad: object) -> None:
    """Unusable values refresh freshness but do not wipe a prior float."""
    store = CircuitStore()
    store.apply(Observation("room_temp", 17.4, channel=1, ts=1.0))
    updated = store.apply(Observation("room_temp", bad, channel=1, ts=2.0))
    assert updated == CircuitState(circuit=1, room_temp=17.4, updated_at=2.0)


async def test_feed_circuits_from_room_fixture() -> None:
    """AtmosSerialFeed.circuits tracks O1 from a captured WG room frame."""
    raw = (FIXTURES / "wg_c0_room1.bin").read_bytes()
    feed = AtmosSerialFeed(ReplaySource(raw))
    await feed.read_once()
    state = feed.circuits.get(1)
    assert state is not None
    assert state.circuit == 1
    assert state.room_temp == pytest.approx(17.4)
    assert state.room_humidity == pytest.approx(31.5)
    assert state.comfort_setpoint == pytest.approx(21.0)
    assert state.reduced_setpoint == pytest.approx(21.5)
    await feed.stop()


def test_pipeline_room_observations_feed_circuit_store() -> None:
    """Decoder channel matches CircuitStore Ox index."""
    pipeline = TelemetryPipeline()
    store = CircuitStore()
    batch = pipeline.decode(decode_frame((FIXTURES / "wg_c0_room1.bin").read_bytes()))
    for observation in batch.observations:
        store.apply(observation)
    state = store.get(1)
    assert state is not None
    assert state.room_temp == pytest.approx(17.4)
    assert state.comfort_setpoint == pytest.approx(21.0)
    assert state.reduced_setpoint == pytest.approx(21.5)


def test_ffc0ff_inferred_channel_excluded_from_circuits() -> None:
    """Lab-inferred FFC0FF channels must not reduce into CircuitState."""
    pipeline = TelemetryPipeline()
    store = CircuitStore()
    batch = pipeline.decode(decode_frame((FIXTURES / "type2_ack.bin").read_bytes()))
    assert batch.frame_address == ADDR_C0_REPLY
    assert all(obs.raw_fields.get("ox_inferred") for obs in batch.observations)
    for observation in batch.observations:
        assert store.apply(observation) is None
    assert store.circuits() == ()


def test_inferred_reply_does_not_pollute_wg_ox_state() -> None:
    """Remap risk: inferred reply channel must not overwrite trusted WG Ox."""
    pipeline = TelemetryPipeline()
    store = CircuitStore()
    wg = pipeline.decode(decode_frame((FIXTURES / "wg_c0_room1.bin").read_bytes()))
    for observation in wg.observations:
        store.apply(observation)
    before = store.get(1)
    assert before is not None
    assert before.room_temp == pytest.approx(17.4)

    # Simulate a remapped panel still stamped as channel 1 by reply shape.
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
        assert store.apply(polluted) is None

    after = store.get(1)
    assert after == before
