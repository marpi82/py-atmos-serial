py-atmos-serial
===============

Async Python library for an **ATMOSNET RS485 bus client**: passive listen,
frame validation, semantic observations, and diagnostics helpers.
It is the serial-side data layer for the Home Assistant integration in
``ha-atmos``. The gateway library ``py-atmos-wg1000`` remains the IP pull side.

**PyPI name:** ``py-atmos-serial``. Import as ``import pyatmos_serial``.

**Status:** ATMOSNET framing (``EE BB``, CRC-8 / CRC-16) and the first telemetry
decoders (C0→WG tag2, display temperatures, short ``FFC0FF`` replies, identify)
are implemented. ``CODEC_IMPLEMENTED`` is ``True``. The library is topology-agnostic:
boiler-only, panels, and/or WG1000 may be present; missing peers reduce coverage.

What works today
----------------

* ``SerialSettings`` defaults to the observed ``57600 8E1`` profile.
* ``SerialPortSource`` / ``ReplaySource`` feed bytes without blocking the loop.
* ``FrameParser`` validates ATMOSNET frames and resynchronizes after noise.
* ``AtmosSerialFeed`` publishes ``ObservationUpdate`` values (semantic keys,
  not WG1000 HOD register ids).
* Diagnostics: ``analyze_capture``, ``BusStats``, ``compare_sessions``, and
  ``python -m pyatmos_serial …``.

What this library does not do
-----------------------------

It does not transmit setpoints yet. Home Assistant should treat raw bytes as
"the port is alive", and decoded observations as the freshness signal for
preferring serial over the WG1000 poll.

Development
-----------

Python 3.13. Version comes from git tags (``hatch-vcs``), with fallback
``0.0.0`` until the first tag.

.. code-block:: bash

   uv sync --group dev --group test
   uv run --group dev --group test poe validate
   python -m pyatmos_serial summary tests/fixtures/sample_bus_chunk.bin
