# AGENTS.md — py-atmos-serial

ATMOSNET **protocol library** for an ATMOS boiler RS485 bus: passive listen,
framing, telemetry observations, diagnostics; later circuit-oriented writes and
peer emulation (ARU/WG-style). Not an HA-only helper — `ha-atmos` consumes this
package.

## Project shape

- **Layout**: src-layout, package `src/pyatmos_serial/`, tests in `tests/`.
- **Python**: `>=3.13.2,<3.15`.
- **PyPI distribution**: `py-atmos-serial` (import as `pyatmos_serial`).
- **Build**: hatchling + hatch-vcs. Never hardcode a version in `pyproject.toml`.
- **Sibling**: `py-atmos-wg1000` is the pull client. This package does not import it.

## Architecture

`SerialPortSource` / `ReplaySource` read bytes. `AtmosSerialFeed` uses
`FrameParser` and `TelemetryPipeline` to publish `ObservationUpdate` values.
`CODEC_IMPLEMENTED` is `True` when framing is available. Missing peers (no WG,
no panels) are normal — fewer observations, not a protocol error.

Product assumptions and roadmap: `docs/architecture/assumptions.rst`,
`docs/architecture/roadmap.rst`. `Observation` is RX-only decode; product state
is `Plant` (`feed.plant`) with circuits O1…O4 + DHW inside and plant sensors
beside them. Site labels/peers stay in consumer config. TX stays armed/off by
default.

Do not invent undocumented opcodes. Prefer diagnostics hooks (`unknown_payloads`,
`compare_sessions`) when extending coverage. A decoded observation is the only
freshness signal Home Assistant may prefer over WG1000. Semantic write APIs
(when added) target `Plant` / circuits, not “impersonate peer X”.

## Commands

```bash
uv sync --group dev --group test --group docs --locked --python 3.13
uv run --group dev --group test poe validate
python -m pyatmos_serial summary path/to/capture.bin
```

Pre-commit hooks exist. **pre-push** runs pytest with an 80% project floor and 100% patch coverage vs `origin/main` (`scripts/check_patch_coverage.sh`). CI uploads `coverage.xml` to Codecov when `CODECOV_TOKEN` is set.

Repository rulesets are applied with `scripts/apply_github_hardening.sh`. Required checks on `main`: `secrets (gitleaks)`, `security (pip-audit)`, `quality (lint + typecheck)`, `tests (3.13)`, `docs-verify`, `build`.

## Conventions

English only. mypy `--strict`. Ruff line length 130, Google docstrings. Async-first: serial reads go through `asyncio.to_thread`. No `Any` in public APIs without cause. Logging via `logging.getLogger(__name__)`; the package root attaches a `NullHandler`.
