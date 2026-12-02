# Changelog

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versions follow CalVer from git tags. This file starts at the sketch.

## Unreleased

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

### Removed

- Unused public `BusFrame` register-shaped shim; wire frames are `AtmosnetFrame` only.

## [2026.9.0a1] - 2026-09-25

### Added

- Passive RS485 listen sketch: port, byte buffer, and `RegisterUpdate` bus.
- Unimplemented codec (`ProtocolUnknownError`, `CODEC_IMPLEMENTED = False`).
- CI, docs, issue templates, and repository hardening script.

This pre-release reserves the PyPI name. It does not decode the bus.
