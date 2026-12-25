# Receiver interface and verification

[Overview](../README.md) · [Installation](raspberry-pi.md)

## Data path

The integrated parser uses selected Basic ID, Location, Beacon, NAN, French Direct ID and BLE extraction routines from [dump3411](https://github.com/ifnull/dump3411/tree/c558b33de5da4566256b12c57122e2f2fa69d1c5). It deliberately omits the original dashboard, raw logging and operator tracking. Do not start a second dump3411 instance or bind the original service to the same port. Wi-Fi frequency selection and tracking run inside the receiver. The independent [readsb JSON feed](https://github.com/wiedehopf/readsb/blob/dev/README-json.md) supplies aircraft.

- `GET /api/v1/traffic` returns version 1, `generatedAtMs`, `demo`, a `radios` object and `targets[]`.
- `GET /api/v1/health` omits targets. A radio may be starting, ok, degraded, in error or timed out. Wi-Fi position counts are cumulative. The ADS-B count is the size of the latest accepted snapshot. An operational receiver with no targets is not proof of empty airspace.
- The collector keeps addresses in RAM and rotates the drone key after 60 seconds of inactivity. Only a position update advances its observation time. Receiver timestamps measure when the software obtained a position, not when the aircraft was at that location. Keep clocks synchronized.
- WGS84 `lat` and `lon` are degrees. `observedAtMs` is UTC Unix time in milliseconds. Speed is m/s and track is degrees. `heightM` uses `heightRef` of `agl`, `takeoff` or `unknown`. Aircraft pressure and geometric altitude are separate meter fields. No implicit conversion between reference surfaces is performed.
- `stale` becomes true after five seconds. Targets expire after 15 seconds. The web service rejects collector snapshots older than three seconds. Test targets must never trigger proximity warnings. The demo flag marks locally generated samples. Broadcasts in the field can be incorrect or simulated and cannot be authenticated by this receiver.
- `tunedMHz` is read back from the radio. `receivedMHz` comes from the [Radiotap channel field](https://www.radiotap.org/fields/Channel.html) of the last accepted position. Missing metadata stays unknown. `rejectedMHz` lists unavailable choices. One radio hears one channel at a time.

## Reproduce the checks

Run from the receiver repository. For the optional integration tests build readsb and the SkyAlarm bundle per the installation guide. Chrome must be installed locally for the browser test. No wireless hardware is used.

```sh
npm ci --ignore-scripts
python3 deploy/build_app.py ../skyalarm-project
READSB_BIN="$PWD/../readsb/readsb" python3 -m unittest discover -s tests -v
npm test
node tests/browser.mjs
```

The Python decoder integration spins up a disposable readsb process bound to loopback. It replays [two published position messages](https://mode-s.org/1090mhz/content/ads-b/3-airborne-position.html) through TCP, verifies the decoded coordinates and removes the temporary feed. This test alone relaxes the readsb reliability filter because a repeated pair of old frames cannot establish a plausible flight path. Live service defaults remain intact.

The browser test checks desktop and mobile layouts, two simulated markers, no external browser requests in local mode, a muted drone, loss of online feeds and loss of the local receiver. It does not test actual online provider availability.

## Field protocol

Use a consenting test operator and a known RID broadcast on each band. Synchronize clocks and compare fixed frequency, hopping and two independent radios in three five-minute runs per configuration. Disconnect the unused sources when isolating one band. Wait for old targets to expire before each run.

```sh
python3 deploy/measure.py --seconds 300
```

The CLI reports seconds with any fresh drone position, first fresh second, longest gap, failed samples and observed Wi-Fi frequencies. It does not distinguish individual drones. Use `--demo` only with the simulator. The report contains neither positions nor aircraft IDs.

Confirm a matching frequency and a decoded position in each case. Record time to first report, 95th-percentile delay to display and losses near obstacles. Unplug one adapter at a time. Check power, thermal stability, startup after a reboot, radio assignment after swapping USB ports and continuous operation for 24 hours. Treat test data as evidence only for the specific equipment, software and site tested.
