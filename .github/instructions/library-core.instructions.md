---
applyTo: "src/pyatmos_serial/**"
---

# Library core

- English only. mypy `--strict`. Ruff line length 130. Google docstrings.
- Async-first. Blocking serial calls go through `asyncio.to_thread`.
- Public names belong in `pyatmos_serial.__all__`.
- This package is a **bus client** (listen / decode; optional write later).
- Topology-agnostic: missing WG1000 or panels must not fail the session.
- Observations use semantic keys; do not expose WG1000 HOD register ids as the public serial API.
- Diagnostics helpers (`analyze_capture`, `BusStats`, `compare_sessions`) stay first-class.
- Logging uses `logging.getLogger(__name__)`. Do not configure logging here.
