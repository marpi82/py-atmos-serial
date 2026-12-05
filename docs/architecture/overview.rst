Architecture
============

``py-atmos-serial`` is the ATMOSNET **protocol library** (bus client today;
``Plant`` state, write ops, and peer emulation later). It listens on RS485 (or a
capture replay via ``ReplaySource``), validates frames, and turns known
payloads into semantic observations. It does not require a WG1000 gateway or
any particular panel on the wire.

Product assumptions and the ordered roadmap live in:

* :doc:`assumptions`
* :doc:`roadmap`

Package boundaries
------------------

.. list-table::
   :header-rows: 1
   :widths: 28 72

   * - Module
     - Responsibility
   * - ``port`` / transport
     - ``ByteSource`` / ``ByteSink`` contracts; serial (default ``57600 8E1``),
       ``ReplaySource``; ``UnarmedByteSink`` refuses TX until operations arm it.
   * - ``protocol``
     - Synchronous ATMOSNET framing (``EE BB``, CRC-8 header, CRC-16/XMODEM
       payload), ``FrameParser``, ``encode_frame`` / ``decode_frame``.
   * - ``telemetry``
     - Payload decoders → ``Observation`` (RX); ``Plant`` reduces them into
       homepage circuits + plant sensors; peer inventory; unknown payloads.
   * - ``diagnostics``
     - Lab helpers: ``iter_frames``, ``BusStats``, ``FrameTrace``,
       ``compare_sessions``, thin ``python -m pyatmos_serial`` CLI.
   * - ``feed`` / ``session``
     - Async listen loop that publishes observation updates and updates
       ``feed.plant``. Passive by default.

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
* ``Observation`` — RX decode fact: semantic ``key``, optional ``channel``,
  engineering ``value``, ``unit``, receive timestamp. Not a WG1000 HOD
  register id and not a display caption id. For room climate,
  ``channel`` ``1…4`` = ACD ``O1…O4``; ``channel`` ``5`` = DHW setpoints.
* ``ObservationBatch`` — observations from one frame (applied together).
* ``Plant`` / ``CircuitState`` — product installation state on
  ``AtmosSerialFeed.plant``. Circuits (Ox + DHW) live inside the plant;
  outdoor / boiler sensors beside them. Labels and peers stay outside.
* ``PeerInventory`` — addresses seen so far, optional identify strings.

Display / info pages on ``000010`` may be fragmented across several frames.
Per-frame decoding covers complete lines; ``decode_display_payloads`` accepts
concatenated payloads when a captioned line straddles a boundary.

Home Assistant
--------------

``ha-atmos`` consumes observation updates for freshness and should map entities
from ``Plant`` (circuits + plant sensors). WG1000 stays a parallel pull source.
Entity registry details live in the integration.

Diagnostics
-----------

Use the same codec the runtime uses::

   python -m pyatmos_serial summary path/to/capture.bin
   python -m pyatmos_serial peers path/to/capture.bin
   python -m pyatmos_serial trace path/to/capture.bin --address 0B0001
   python -m pyatmos_serial compare a.bin b.bin

Read-only first
---------------

The session is passive by default. Transmitting setpoints remains a later
armed ``operations`` layer on **Plant** / circuit commands once
request/response rules are verified against labeled captures — not a
parallel Observation write API, and not “send as ARU vs WG”.
