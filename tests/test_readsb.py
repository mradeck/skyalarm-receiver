"""Optional real decoder test with disposable, loopback-only readsb."""

import json
import os
import socket
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from skyreceiver.traffic import aircraft


@unittest.skipUnless(
    os.environ.get("READSB_BIN"), "Set READSB_BIN for decoder integration"
)
class ReadsbTest(unittest.TestCase):
    def test_real_decoder(self):
        # Published CPR example, https://mode-s.org/1090mhz/content/ads-b/3-airborne-position.html
        frames = [
            b"*8D40621D58C386435CC412692AD6;\n",
            b"*8D40621D58C382D690C8AC2863A7;\n",
        ]
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        with tempfile.TemporaryDirectory() as out:
            p = subprocess.Popen(
                [
                    os.environ["READSB_BIN"],
                    "--quiet",
                    # Alternating the same two historic frames cannot establish
                    # a reliable track. Never use this setting for the live service.
                    "--json-reliable=-1",
                    "--net",
                    "--net-bind-address=127.0.0.1",
                    f"--net-ri-port={port}",
                    f"--write-json={out}",
                    "--write-json-every=0.25",
                ]
            )
            try:
                for _ in range(50):
                    self.assertIsNone(p.poll())
                    try:
                        stream = socket.create_connection(
                            ("127.0.0.1", port), timeout=1
                        )
                        break
                    except OSError:
                        time.sleep(0.1)
                else:
                    self.fail("readsb did not start")
                with stream:
                    for i in range(24):
                        stream.sendall(frames[i % 2])
                        time.sleep(0.2)
                        path = Path(out) / "aircraft.json"
                        if path.exists():
                            doc = json.loads(path.read_text())
                            rows = aircraft(doc, time.time())
                            if "icao:40621d" in rows:
                                row = rows["icao:40621d"]
                                self.assertAlmostEqual(row["lat"], 52.26, delta=0.01)
                                self.assertAlmostEqual(row["lon"], 3.93, delta=0.03)
                                return
                    self.fail(f"No position in {path.read_text()[:750]}")
            finally:
                p.terminate()
                p.wait(timeout=5)
