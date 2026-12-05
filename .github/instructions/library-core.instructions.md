---
applyTo: "src/pyatmos_serial/**"
---

# Library core

- English only. mypy `--strict`. Ruff line length 130. Google docstrings.
- Async-first. Blocking serial calls go through `asyncio.to_thread`.
- Public names belong in `pyatmos_serial.__all__`.
- This package is the ATMOSNET **protocol library** (listen / decode; Plant state; later armed write, peer emulation). Not HA-specific.
- Topology-agnostic: missing WG1000 or panels must not fail the session.
- Observations are RX decode facts (semantic keys); do not expose WG1000 HOD register ids as the public serial API.
- Product R/W surface is `Plant` (circuits O1…O4 + DHW inside the plant). Site labels and ARU/WG binding stay outside the codec. See `docs/architecture/assumptions.rst`.
- Diagnostics helpers (`analyze_capture`, `BusStats`, `compare_sessions`) stay first-class.
- Logging uses `logging.getLogger(__name__)`. Do not configure logging here.
