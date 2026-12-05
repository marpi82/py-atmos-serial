Library assumptions
===================

``py-atmos-serial`` is the **ATMOSNET protocol library**. Home Assistant
(``ha-atmos``), lab tools, and peer emulators (ARU10 / ARU30 / WG1000-style)
are consumers of this package. They must not re-implement framing or invent
wire fields.

Product intent
--------------

* Universal protocol stack: listen, decode, (later) write, and (later) emulate
  bus peers — not an HA-only helper.
* ``ha-atmos`` stays a thin integration: subscribe to observations, call
  circuit-oriented commands, map entities. No ATMOSNET codecs inside HA.
* ``py-atmos-wg1000`` remains a separate **pull** client for the gateway
  WebSocket API. This package does not import it. Dual-path policy lives in
  ``ha-atmos``.
* Community research (IronAI / ATMOSNET-Research, Dennis218, lab captures)
  informs codecs and tests; proprietary or unsafe TX helpers stay out of the
  default public surface until reviewed.

Layers
------

.. list-table::
   :header-rows: 1
   :widths: 22 78

   * - Layer
     - Responsibility
   * - Transport
     - Byte sources/sinks: serial (default ``57600 8E1``), TCP tap, ``ReplaySource``.
   * - Codec
     - Sync ``EE BB``, CRC-8 header, CRC-16/XMODEM payload, encode/decode frames.
   * - State / circuits
     - Semantic model keyed by ACD **O1…O4** (and later TUV/CWU), not by peer
       address or site label.
   * - Peer roles
     - Listen-only client; later optional emulators (ARU10, ARU30, WG-like) and
       write-capable clients sharing the same codec and state model.
   * - Safety
     - Receive-only by default. Any transmit path requires explicit arming and
       documented evidence. Never default-on against a live burner.

Circuit model (ACD Ox, not peer identity)
-----------------------------------------

``CircuitState`` is keyed by the **controller’s room/heating index**
``O1…O4`` → public ``circuit`` ``1…4``. That index is what the ACD configures,
what C0 tag2 uses as ``sub`` ``1…4``, and what Observation ``channel`` already
carries. Lab notes that say “C0 slot0” mean the same as ``O1`` / ``circuit=1``
(0-based shorthand only — not the API).

* A circuit **exists in the ACD** whether or not an ARU or room sensor is
  assigned. Missing measurements leave fields empty; they do not delete the
  circuit. ``CircuitStore`` is **bus-backed and lazy**: an Ox appears after the
  first matching observation, not as a full configured inventory from the ACD.
* Peer→Ox binding is **installation config on the ACD** (remap, swap, two
  panels on one Ox, Ox with no panel). The library must not hard-code
  “ARU10 = Dom = circuit 1”.
* Site labels (Dom/Poddasze) and peer roles belong in consumer config (HA /
  lab), not in the codec.
* **TUV / CWU (DHW)** is a separate homepage-style slot (comfort/reduced /
  regime on the gateway) — not an Ox room, not an ARU. Model it beside Ox
  later (e.g. ``circuit=5`` / ``kind=dhw``), not as a peer.
* **Return protection**, VF/MK mixers, pumps, and similar plant functions are
  **not** Ox circuits; keep them outside ``CircuitState`` until a dedicated
  plant model exists.

Cyclic type-2 replies commonly use the shared address ``FFC0FF``. Electrical
direction and peer identity are not a stable “from ARU10” stamp on every
update. ``CircuitStore`` applies room climate only when the Ox index is
**decoded from the payload** (C0 tag2 ``sub`` → ``channel``). Compact
``FFC0FF`` replies that stamp channel from a lab peer-shape heuristic are
marked ``ox_inferred`` and stay out of circuit reduction until binding is
verified — otherwise a remapped ARU could mix one room’s temp into another
Ox’s setpoints.

Lab mapping (one installation, 2026-12-04; **example only**, remappable)::

   Dom      · O1 · ARUa/ARU10 · WG RSEa/HSEa · bus ``05041A`` · tag2 sub1
   Poddasze · O2 · ARUb/ARU30 · WG RSEb/HSEb · bus ``0308C2`` · tag2 sub2

Public setpoints/modes target **``circuit`` (Ox)**. Whether the change was
made on a wall panel or in the WG1000 UI matters for *wire encoding research*;
it must not fork the semantic command surface.

Write path
----------

* Do not assume ARU panel writes and WG1000 writes are bit-identical until
  labeled captures prove it (slot index, record/subid, gates).
* ARU dial offset (±3) is not yet mapped to C0 comfort/reduced fields; do not
  invent a field for it.
* Emulation of ARU/WG for research is in scope for this library; shipping a
  silent TX default is not.

Evidence rules
--------------

* No undocumented opcodes or field meanings without a capture-backed test.
* Prefer a new telemetry decoder over guessing inside the frame parser.
* Unknown payloads stay visible via diagnostics (``unknown_payloads``,
  session compare).
* Missing peers (no WG, no panels) are normal — fewer observations, not a
  protocol error.

Next natural step
-----------------

See :doc:`roadmap`.
