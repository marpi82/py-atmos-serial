# Changelog

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versions follow CalVer from git tags. This file starts at the sketch.

## Unreleased

### Added

- `Plant` / `PlantSnapshot`: product installation state on `AtmosSerialFeed.plant`
  (homepage circuits + outdoor/boiler sensors).
- DHW/TUV as `circuit` 5 (`kind="dhw"`); C0 tag2 sub5 emits `comfort_setpoint`
  on channel 5 (SF target). WF stays `boiler_temp` on the plant.
- Transport contracts: `ByteSource` / `ByteSink` on `port`; `UnarmedByteSink`
  placeholder that refuses TX until armed encode exists.

### Changed

- Breaking: removed public `CircuitStore` and `AtmosSerialFeed.circuits`.
  Use `Plant` / `feed.plant` (circuits live inside the plant).
- `CircuitState` gains keyword-only `kind` (`ox` | `dhw`); constants
  `CIRCUIT_OX_MAX`, `CIRCUIT_DHW` (`CIRCUIT_MAX` is now 5).
- `ByteSource` lives in `port` (still re-exported from `feed` / package root).

## [2026.12.0a1] - 2026-12-02

### Added

- ATMOSNET framing (`EE BB`, CRC-8 / CRC-16), `FrameParser`, encode/decode helpers.
- Telemetry pipeline with C0→WG, display, `FFC0FF` reply, and identify decoders.
- Semantic `Observation` / `ObservationUpdate` feed (not HOD register ids or caption ids).
- Display caption map and on/off text refs (`2007`/`2008`) → engineering observations;
  multi-frame `decode_display_payloads` for info blocks that span transport frames
  (caption coverage from AC16D PRG 2.0x captures, including community fixture input).
- Diagnostics: `analyze_capture`, `BusStats`, `compare_sessions`, CLI module.
- `ReplaySource` and default UART profile `57600 8E1`.
- Topology-agnostic peer inventory; unknown-payload hooks for further RE.

### Changed

- Public API shifts from placeholder `RegisterUpdate` to observation batches.
- Docs describe a topology-agnostic bus client (passive listen first).
- Feed always publishes decoded observations (HA freshness), with bounded event queues.
- Display pages strip page envelopes before multi-frame record reassembly in the pipeline.
- Stream parser, peer inventory, and capture loaders enforce size caps.
- `ReplaySource` waits at EOF (idle timeout / `close()`, no busy-loop); unsupported frame kinds are not counted as CRC failures.
- `load_capture` accepts ASCII hex frame dumps (``#`` comments) as well as raw `.bin`.
- `parse_buffer` feeds large captures in bounded chunks (no head trim under the parser limit).
- Display WF/SF fallbacks match ATMOS channel meaning (WF=boiler water, SF=DHW); VF1/VF2 use `flow_temp` channels 1/2.
- Compact C0 replies omit wire-zero room fields; feed `stop()` always closes the source.
- Display pipeline prefers injected decoders and avoids republishing cached captions as fresh.

### Removed

- Unused public `BusFrame` register-shaped shim; wire frames are `AtmosnetFrame` only.

## [2026.9.0a1] - 2026-09-25

### Added

- Passive RS485 listen sketch: port, byte buffer, and `RegisterUpdate` bus.
- Unimplemented codec (`ProtocolUnknownError`, `CODEC_IMPLEMENTED = False`).
- CI, docs, issue templates, and repository hardening script.

This pre-release reserves the PyPI name. It does not decode the bus.
