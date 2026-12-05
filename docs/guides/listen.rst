Listening
=========

Open a port when you have an adapter on the bus. This path does not transmit.
Defaults are the observed ATMOSNET profile ``57600 8E1``.

.. code-block:: python

   import asyncio

   from pyatmos_serial import AtmosSerialFeed, SerialPortSource, SerialSettings

   async def main() -> None:
       settings = SerialSettings(port="/dev/ttyUSB0")
       source = SerialPortSource(settings)
       await source.open()
       feed = AtmosSerialFeed(source)
       feed.start()
       async for update in feed.bus.subscribe():
           obs = update.observation
           print(obs.key, obs.channel, obs.value, obs.unit)
           ox = feed.plant.circuit(obs.channel) if obs.channel else None
           if ox is not None:
               print(ox.circuit, ox.kind, ox.room_temp, ox.comfort_setpoint)
           print(feed.plant.outdoor_temp, feed.plant.boiler_temp)
           break
       await feed.stop()

   asyncio.run(main())

``feed.plant`` holds installation state: homepage circuits (``O1…O4`` and DHW)
plus plant sensors reduced from observations. ``feed.bytes_seen`` increases when
the adapter delivers bytes. Serial freshness for Home Assistant should follow
published observations, not raw byte counts.

Offline captures
----------------

.. code-block:: python

   from pyatmos_serial import ReplaySource, AtmosSerialFeed, analyze_capture

   report, stats, traces, pipeline = analyze_capture("capture.bin")
   print(stats.summary())
   print(pipeline.peers.summary())

Raw ``.bin`` dumps and ASCII hex captures (one frame per line, ``#`` comments
allowed) both work with ``analyze_capture`` / ``python -m pyatmos_serial``.
