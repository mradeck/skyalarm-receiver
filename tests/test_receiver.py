import json
import random
import socket
import struct
import tempfile
import threading
import time
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import MagicMock, patch

from skyreceiver import decode, demo, odid, radios, traffic
from skyreceiver.__main__ import handler, load, write

LISTING = """phy#1
    Interface rid5
        type monitor
phy#0
    Interface wlan0
        type managed
"""
BANDS = """Frequencies:
  * 2437 MHz [6] (20.0 dBm)
  * 5745 MHz [149] (no IR)
  * 5260 MHz [52] (23 dBm) (radar detection)
  * 5825 MHz [165] (disabled)
"""


class RadioTests(unittest.TestCase):
    def test_validate(self):
        config = json.loads(Path("receiver.example.json").read_text())
        self.assertEqual(radios.validate(config), ["rid24", "rid5", "ble", "adsb"])
        spec = {"interface": "rid5", "frequencies_mhz": [2437, 5745]}
        self.assertEqual(radios.validate({"wifi": [spec]}), ["rid5"])
        for bad in [
            {},
            {"wifi": [spec, spec]},
            {"wifi": [dict(spec, frequencies_mhz=[149])]},
            {"wifi": [dict(spec, dwell_ms=0)]},
            {"wifi": [dict(spec, interface="--help")]},
            {"readsb": "relative"},
            {"ble_adapter": 1},
            {"unknown": False},
        ]:
            with self.assertRaises(ValueError):
                radios.validate(bad)

    def test_phy(self):
        self.assertEqual(radios.phy_for("rid5", LISTING), "phy1")
        for dev, listing in [
            ("wlan0", LISTING),
            ("rid5", LISTING.replace("phy#0", "Interface other")),
        ]:
            with self.assertRaises(ValueError):
                radios.phy_for(dev, listing)
        self.assertEqual(radios.allowed(BANDS), {2437, 5745})

    @patch("skyreceiver.radios.iw")
    def test_verify_tuning(self, iw):
        iw.return_value = "type monitor\nchannel 149 (5745 MHz), width: 20 MHz"
        radios.tune("rid5", 5745)
        self.assertEqual(
            iw.call_args_list[0].args, ("dev", "rid5", "set", "freq", "5745", "HT20")
        )
        with self.assertRaises(ValueError):
            radios.tune("rid5", 2437)

    @patch("skyreceiver.radios.iw")
    def test_hopping(self, iw):
        events = []
        stop = threading.Event()
        store = traffic.Store(["rid5"])

        def wireless(*args):
            if args == ("dev",):
                return LISTING
            if args[0] == "phy":
                return BANDS
            if args[-1] == "info":
                return f"type monitor\nchannel 1 ({events[-1]} MHz)"
            events.append(int(args[-2]))

        iw.side_effect = wireless
        fake = MagicMock()

        def recv(size):
            if len(events) > 1:
                stop.set()
            return demo.beacon(events[-1], demo.pack(50, 10))

        fake.recv.side_effect = recv
        with (
            patch.object(socket, "AF_PACKET", 17, create=True),
            patch.object(socket, "socket") as sock,
        ):
            sock.return_value.__enter__.return_value = fake
            radios.listen(
                dict(
                    interface="rid5", frequencies_mhz=[2437, 5745, 5825], dwell_ms=100
                ),
                store,
                stop,
            )
        self.assertEqual(events, [2437, 5745])
        output = store.snapshot()
        self.assertEqual(output["radios"]["rid5"]["rejectedMHz"], [5825])
        self.assertEqual(output["targets"][0]["sources"], ["rid-wifi24", "rid-wifi5"])

    def test_worker_failure_isolated(self):
        store = traffic.Store(["rid5", "ble"])
        stop = threading.Event()

        def fail():
            stop.set()
            raise OSError("sensitive message")

        radios.supervise("rid5", fail, store, stop)
        self.assertEqual(store.health["rid5"]["state"], "error")
        self.assertNotIn("sensitive", str(store.health))
        self.assertEqual(store.health["ble"]["state"], "starting")


class DecoderTests(unittest.TestCase):
    def setUp(self):
        self.now = 1000
        self.store = traffic.Store(
            ["rid24", "rid5", "adsb", "ble"], clock=lambda: self.now
        )

    def test_multiband(self):
        for radio, frequency in [("rid24", 2437), ("rid5", 5745)]:
            mac, received, data = decode.wifi(demo.beacon(frequency, demo.pack(50, 10)))
            self.assertEqual(received, frequency)
            self.store.rid(radio, mac, data, received)
        self.store.rid(
            "ble", "ble-demo", decode.bluetooth({"FFFA": b"\x0d\0" + demo.pack(50, 10)})
        )
        (track,) = self.store.snapshot()["targets"]
        self.assertEqual(track["sources"], ["rid-ble", "rid-wifi24", "rid-wifi5"])
        self.assertEqual((track["heightM"], track["heightRef"]), (20, "takeoff"))
        self.assertNotIn("SKYALARM-DEMO", str(self.store.snapshot()))
        self.assertNotIn("ble-demo", str(self.store.snapshot()))

    def test_legacy_and_age(self):
        payload = demo.pack(50, 10, True)

        def feed(block):
            self.store.rid(
                "ble", "device", decode.bluetooth({"fffa": b"\x0d\0" + block})
            )

        feed(payload[28:])
        self.assertEqual(self.store.snapshot()["targets"], [])
        feed(payload[3:28])
        feed(payload[28:])
        first = self.store.snapshot()["targets"][0]
        self.assertEqual(first["heightRef"], "agl")
        self.now += 6
        feed(payload[3:28])
        self.assertTrue(self.store.snapshot()["targets"][0]["stale"])
        self.now += 10
        self.assertEqual(self.store.snapshot()["targets"], [])
        self.now += 61
        feed(payload[3:28])
        feed(payload[28:])
        self.assertNotEqual(first["key"], self.store.snapshot()["targets"][0]["key"])

    def test_nan(self):
        payload = demo.pack(48, 9)
        sda = (
            odid.ODID_NAN_SERVICE_ID
            + b"\0\0\x10"
            + bytes([len(payload) + 1, 0])
            + payload
        )
        header = demo.beacon(5745, payload)[:13] + b"\xd0" + bytes(23)
        action = b"\x04\x09\x50\x6f\x9a\x13\x03" + struct.pack("<H", len(sda)) + sda
        self.assertEqual(decode.wifi(header + action)[2][1]["latitude"], 48)
        self.assertIsNone(decode.wifi(header + action[:-4]))

    def test_fr(self):
        data = bytes.fromhex("020241420404000186a0050400030d4007020014")
        msg = odid.parse_frdid(data)
        self.assertEqual(msg["height_type"], "Above Takeoff")
        self.assertNotIn("takeoff_lat", msg)

    def test_radiotap_alignment(self):
        self.assertEqual(
            decode.radiotap(struct.pack("<BBHIIHH", 0, 0, 16, 0x80000008, 0, 5745, 0)),
            (16, 5745),
        )
        self.assertEqual(decode.radiotap(struct.pack("<BBHI", 0, 0, 8, 0)), (8, None))
        self.assertIsNone(decode.radiotap(struct.pack("<BBHI", 0, 0, 8, 8)))
        self.assertIsNone(decode.radiotap(struct.pack("<BBHIB", 0, 0, 9, 2, 64)))

    def test_truncation(self):
        data = demo.beacon(5745, demo.pack(50, 10))
        for size in range(len(data)):
            self.assertIsNone(decode.wifi(data[:size]))
        rng = random.Random(44)
        for size in range(300):
            block = rng.randbytes(size)
            decode.wifi(data[:37] + block)
            decode.bluetooth({"fffa": block})
        self.assertIsNone(decode.bluetooth({"abcd": demo.pack(48, 9)}))

    def test_readsb(self):
        plane = dict(
            lat=50, lon=0, alt_baro=1000, hex="ABCDEF", seen_pos=3, seen=0, gs=90
        )
        bad = [
            dict(plane, **x)
            for x in [
                dict(seen_pos=None),
                dict(lat=91),
                dict(lon=False),
                dict(alt_baro="ground"),
                dict(seen_pos=30),
                dict(hex="xyz"),
                dict(lat=float("nan")),
            ]
        ]
        self.store.adsb(dict(now=1000, aircraft=bad))
        self.assertFalse(self.store.snapshot()["targets"])
        self.store.adsb(dict(now=1000, aircraft=[plane, dict(plane, seen_pos=6)]))
        (target,) = self.store.snapshot()["targets"]
        self.assertEqual(target["pressureAltitudeM"], 304.8)
        self.assertEqual(target["observedAtMs"], 997000)
        self.assertEqual(target["key"], "icao:abcdef")
        self.assertEqual(target["speedMps"], 46.3)
        for stamp in [999, 990, 1020, 1000000000]:
            with self.assertRaises(ValueError):
                self.store.adsb(dict(now=stamp, aircraft=[]))
        self.now += 13
        self.assertFalse(self.store.snapshot()["targets"])

    def test_file_worker(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "aircraft.json"
            p.write_text('{"now":1000,"aircraft":[]}')
            stop = MagicMock()
            stop.is_set.side_effect = [False, True]
            radios.readsb(p, self.store, stop)
            self.assertEqual(self.store.health["adsb"]["state"], "ok")
            self.now += 6
            self.assertEqual(
                self.store.snapshot()["radios"]["adsb"]["state"], "timeout"
            )

    def test_snapshot_file(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "traffic.json"
            write(p, {"generatedAtMs": time.time() * 1000})
            self.assertIn("generatedAtMs", load(p))
            write(p, {"generatedAtMs": 0})
            with self.assertRaises(ValueError):
                load(p)

    def test_http(self):
        self.store.demo = True
        demo.tick(self.store)
        with ThreadingHTTPServer(
            ("127.0.0.1", 0), handler(self.store.snapshot)
        ) as server:
            t = threading.Thread(target=server.serve_forever, daemon=True)
            t.start()
            self.addCleanup(server.shutdown)
            try:
                for path, code in [
                    ("/", 200),
                    ("/api/v1/traffic", 200),
                    ("/api/v1/health", 200),
                    ("/../LICENSE", 404),
                ]:
                    conn = HTTPConnection("127.0.0.1", server.server_port, timeout=2)
                    conn.request("GET", path)
                    response = conn.getresponse()
                    self.assertEqual(response.status, code)
                    if "api" in path:
                        self.assertEqual(
                            response.getheader("Cache-Control"), "no-store"
                        )
                        doc = json.load(response)
                        if path.endswith("traffic"):
                            self.assertEqual(len(doc["targets"]), 2)
                            self.assertTrue(all(x["test"] for x in doc["targets"]))
                        else:
                            self.assertNotIn("targets", doc)
                    conn.close()
                conn = HTTPConnection("127.0.0.1", server.server_port, timeout=2)
                conn.request(
                    "GET", "/api/v1/traffic", headers={"Host": "other.example"}
                )
                self.assertEqual(conn.getresponse().status, 403)
                conn.close()
            finally:
                server.shutdown()
                t.join()
