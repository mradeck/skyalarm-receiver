# SkyAlarm Receiver

[Deutsch](README.de.md) · [Raspberry Pi installation](docs/raspberry-pi.md) · [API and tests](docs/interface.md)

Track nearby drone Remote ID and aircraft ADS-B reports on a Raspberry Pi. Run a private dashboard or build a local edition of [SkyAlarm](https://skyalarm.netlify.app/skyalarm.html). No Layer400 account, cloud upload or subscription is required.

**Experimental.** The software has been tested with synthetic radio frames, an actual readsb process and browser simulations. Field reception, Bluetooth controller compatibility and Raspberry Pi power stability still need verification. Missing reports never establish that the airspace is clear. Do not use this as a collision avoidance system.

![Receiver dashboard showing one simulated drone and one simulated aircraft](docs/demo.png)

## Try it without hardware

From the repository root with Python 3.11 or later, run the following command. The demo has no third-party runtime dependencies.

```sh
python3 -m skyreceiver --demo
```

Open [the dashboard](http://127.0.0.1:8754/). All positions are synthetic, near Munich. The demo passes Wi-Fi and BLE samples through the decoders in memory and emits no radio signals. Stop with Ctrl+C.

## What runs on the Pi

- **Wi-Fi Remote ID.** Listen on one dedicated monitor adapter per physical radio. Choose one fixed frequency, alternate between several frequencies or run two adapters simultaneously. The example uses 2437 and 5745 MHz. Actual channel availability depends on the radio, driver and local rules.
- **Bluetooth LE.** Passive BlueZ advertisement monitoring with Bleak. Extended advertising and long-range reception depend on the entire Bluetooth stack.
- **Aircraft.** Read a local readsb aircraft.json file. Reuse an existing installation or run the optional RTL-SDR unit. No forwarding to tracking networks is configured.
- **Privacy.** Short-lived random drone keys, no position history database, no raw frame logs and no pilot locations in the API. Aircraft addresses and live positions remain sensitive. The HTTP listener binds to loopback.
- **SkyAlarm.** The optional local build adds local, hybrid and online modes. Local mode uses a relative plot without remote map tiles, weather or zone data. Drone proximity is horizontal. Without terrain data the aircraft height alarm is disabled in local and hybrid mode.

## Development

```sh
python3 -m unittest discover -s tests -v
node --test tests/*.test.mjs
```

See the [integration notes](docs/interface.md) for the readsb, Chrome and field tests. CI also builds readsb with RTL-SDR support and boots the Linux services against test data.

## License and credits

Original work is licensed under [MIT](LICENSE). The integrated parser is adapted from [dump3411](https://github.com/ifnull/dump3411/tree/c558b33de5da4566256b12c57122e2f2fa69d1c5) under [Daniel Smith’s MIT license](skyreceiver/odid/LICENSE). The station replaces its radio scheduling, tracking and web server. [readsb](https://github.com/wiedehopf/readsb) runs as a separate GPL-3.0-or-later program. SkyAlarm and Leaflet are supplied separately for the optional local build. Keep their respective rights and notices intact.
