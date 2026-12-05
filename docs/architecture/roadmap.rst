Roadmap (protocol library)
==========================

Ordered so each step feeds HA *and* peer simulation without forking APIs.

Done (baseline)
---------------

* ATMOSNET framing codec (``EE BB``, CRCs) and ``CODEC_IMPLEMENTED = True``.
* Passive listen / replay → semantic ``Observation`` feed.
* Decoders for display, WG C0 tag2/tag3, compact ``FFC0FF`` replies, identify.
* Diagnostics CLI (``summary``, ``peers``, ``trace``, ``compare``).
* ``CircuitState`` / ``CircuitStore`` on ACD Ox (``circuit`` 1…4 = O1…O4): room
  climate reduce + ``AtmosSerialFeed.circuits``; labels/peers stay in consumer
  config.

Next
----

1. Optional TUV/CWU slot beside Ox (same setpoint shape, different kind).
2. Capture-driven tests from longer lab dumps; keep TX disabled.
3. Then labeled write captures (below).

Then
----

1. **Labeled write captures** — short passive dumps: ARU10/ARU30/WG ×
   setpoint and mode, with wall-clock markers (RAW Recorder-style). Prove
   slot index and record shape.
2. **Operations layer** — armed TX helpers that build verified frames; tests
   against captures; no silent TX.
3. **Peer emulators** — optional ARU10 / ARU30 / WG-like roles on the same
   codec + circuit state (lab / research), still behind explicit arming.
4. **ha-atmos** — re-enable serial config; map ``CircuitState`` to entities;
   WG1000 remains fallback pull.

Out of scope for the library core
---------------------------------

* Home Assistant entity registries, config flows, HACS packaging.
* Shipping manufacturer firmware or private live dumps.
* Default-on bus writes or silent WG impersonation on a live boiler.
