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
* ``ha-atmos`` stays a thin integration: subscribe to observations for
  freshness, read/write through **Plant** / circuits, map entities. No ATMOSNET
  codecs inside HA.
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
   * - Observation (RX)
     - Decoded bus facts only. Not the product write surface.
   * - Plant
     - Installation state: homepage **circuits** (O1…O4 + DHW) **inside** the
       plant, plus plant sensors (outdoor, boiler water, …). Read now; armed
       write commands later on the same object.
   * - Peer roles
     - Listen-only client; later optional emulators (ARU10, ARU30, WG-like)
       sharing the same codec and Plant model.
   * - Safety
     - Receive-only by default. Any transmit path requires explicit arming and
       documented evidence. Never default-on against a live burner.

Observation vs Plant
--------------------

* **Observation** — RX decode output (semantic key, value, optional channel).
  Feeds ``ValueStore``, diagnostics, and ``Plant.apply``. It is not “developer
  only”, but it is **not** the R/W model of the installation.
* **Plant** — product state of the ACD installation. Circuits and plant sensors
  live here because they live in the controller physically. Future
  ``set_comfort(circuit, …)`` (or equivalent) targets Plant / a circuit on it,
  then an armed operations layer encodes TX frames — not a parallel
  Observation write fork.

Circuit model (ACD Ox + DHW, not peer identity)
-----------------------------------------------

``CircuitState`` is a **sub-state of Plant**, keyed by homepage index:

* ``1…4`` = ACD ``O1…O4`` (``kind="ox"``), matching C0 tag2 ``sub`` /
  Observation ``channel``.
* ``5`` = DHW / TUV / CWU (``kind="dhw"``), matching tag2 ``sub`` 5 / WG TUV.

Lab notes that say “C0 slot0” mean the same as ``O1`` / ``circuit=1``
(0-based shorthand only — not the API).

* A circuit **exists in the ACD** whether or not an ARU or room sensor is
  assigned. Missing measurements leave fields empty; they do not delete the
  circuit. Plant circuit maps are **bus-backed and lazy**: an index appears
  after the first matching observation, not as a full configured inventory.
* Peer→Ox binding is **installation config on the ACD** (remap, swap, two
  panels on one Ox, Ox with no panel). The library must not hard-code
  “ARU10 = Dom = circuit 1”.
* Site labels (Dom/Poddasze) and peer roles belong in consumer config (HA /
  lab), not in the codec.
* **Return protection**, VF/MK mixers, pumps, burner, and similar functions are
  plant sensors/actuators on Plant (catalog grows over time) — **not** extra
  homepage circuits.
* Tag2 sub5 ``@19`` / WF is **boiler water** on Plant, not DHW
  ``reduced_setpoint``.

Cyclic type-2 replies commonly use the shared address ``FFC0FF``. Electrical
direction and peer identity are not a stable “from ARU10” stamp on every
update. Plant applies room climate only when the Ox index is **decoded from
the payload** (C0 tag2 ``sub`` → ``channel``). Compact ``FFC0FF`` replies that
stamp channel from a lab peer-shape heuristic are marked ``ox_inferred`` and
stay out of circuit reduction until binding is verified.

Lab mapping (one installation, 2026-12-04; **example only**, remappable)::

   Dom      · O1 · ARUa/ARU10 · WG RSEa/HSEa · bus ``05041A`` · tag2 sub1
   Poddasze · O2 · ARUb/ARU30 · WG RSEb/HSEb · bus ``0308C2`` · tag2 sub2

Public setpoints/modes target **``circuit``** (Ox or DHW). Whether the change
was made on a wall panel or in the WG1000 UI matters for *wire encoding
research*; it must not fork the semantic command surface.

Write path
----------

* Transport direction: ``ByteSource`` (RX) is live; ``ByteSink`` is the TX
  contract. ``UnarmedByteSink`` raises ``NotImplementedError`` on every write
  until capture-backed encode + explicit arming exist.
* Semantic writes go through Plant / circuit APIs (when added), then armed TX
  helpers that use a real sink — not Observation.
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
