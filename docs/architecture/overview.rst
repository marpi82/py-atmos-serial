Architecture
============

``py-atmos-serial`` is an ATMOSNET **bus client**. It listens on RS485 (or a
capture replay via ``ReplaySource``), validates frames, and turns known
payloads into semantic observations. It does not require a WG1000 gateway or
any particular panel on the wire.

Package boundaries
------------------

.. list-table::
   :header-rows: 1
   :widths: 28 72

   * - Module
     - Responsibility
   * - ``port`` / transport
     - Async byte sources: serial (default ``57600 8E1``), ``ReplaySource`` for
       captures. A future transmit-capable sink can share the same session.
   * - ``protocol``
     - Synchronous ATMOSNET framing (``EE BB``, CRC-8 header, CRC-16/XMODEM
       payload), ``FrameParser``, ``encode_frame`` / ``decode_frame``.
   * - ``telemetry``
     - Payload decoders → ``Observation`` / ``ObservationBatch``. Peer
       inventory from observed addresses. Unknown payloads are recorded for
       further reverse engineering.
   * - ``diagnostics``
     - Lab helpers: ``iter_frames``, ``BusStats``, ``FrameTrace``,
       ``compare_sessions``, thin ``python -m pyatmos_serial`` CLI.
   * - ``feed`` / ``session``
     - Async listen loop that publishes observation updates. Passive by default.

The library has no runtime dependency on Home Assistant or ``py-atmos-wg1000``.

Topology
--------

Valid installations include boiler-only (ACD03/ACD04), boiler plus panels,
boiler plus WG1000, or a full lab mix. Missing peers reduce coverage; they do
not fail the session. Decoders are registered per message family and simply
do not match when that traffic is absent.

Data model
----------

* ``AtmosnetFrame`` — validated wire frame (sequence, kind, address, payload).
* ``Observation`` — stable semantic ``key``, optional ``channel``, engineering
  ``value``, ``unit``, receive timestamp. Not a WG1000 HOD register id and not
  a display caption id (caption ids stay in ``raw_fields`` for diagnostics).
* ``ObservationBatch`` — observations from one frame (applied together).
* ``PeerInventory`` — addresses seen so far, optional identify strings.

Display / info pages on ``000010`` may be fragmented across several frames.
Per-frame decoding covers complete lines; ``decode_display_payloads`` accepts
concatenated payloads when a captioned line straddles a boundary.

Home Assistant
--------------

``ha-atmos`` consumes observation updates from the serial feed and keeps the
WG1000 WebSocket path as a parallel pull source. Freshness is driven by
decoded observations (not raw bytes). Entity mapping from observation keys
lives in the integration.

Diagnostics
-----------

Use the same codec the runtime uses::

   python -m pyatmos_serial summary path/to/capture.bin
   python -m pyatmos_serial peers path/to/capture.bin
   python -m pyatmos_serial trace path/to/capture.bin --address 0B0001
   python -m pyatmos_serial compare a.bin b.bin

Read-only first
---------------

The session is passive by default. Transmitting setpoints as a bus client
remains a later ``operations`` layer once request/response rules are verified.
