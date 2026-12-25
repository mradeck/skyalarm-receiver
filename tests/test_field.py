import asyncio
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from deploy.measure import summarize
from skyreceiver import demo, radios, traffic


class Field(unittest.TestCase):
    def test_loss(self):
        empty = dict(generatedAtMs=10000, targets=[], radios={})
        sample = dict(
            generatedAtMs=10000,
            targets=[dict(kind="drone", stale=False)],
            radios={"rid5": {"receivedMHz": 5745, "lastPositionMs": 9600}},
        )
        stale = dict(sample, targets=[dict(kind="drone", stale=True)])
        self.assertEqual(
            summarize(iter([empty, sample, None, stale, sample])),
            dict(
                seconds=5,
                firstFreshSecond=1,
                freshSeconds=2,
                longestGapSeconds=2,
                unavailableSeconds=1,
                observedMHz=[5745],
            ),
        )

    def test_passive_ble(self):
        stop = threading.Event()
        store = traffic.Store(["ble"])
        params = {}

        class Scanner:
            def __init__(self, callback, **kwargs):
                params.update(kwargs)
                self.callback = callback

            async def __aenter__(self):
                self.callback(
                    SimpleNamespace(address="test"),
                    SimpleNamespace(
                        service_data={"fffa": b"\x0d\0" + demo.pack(47, 10, True)}
                    ),
                )
                stop.set()

            async def __aexit__(self, *args):
                pass

        with patch.dict(
            "sys.modules", {"bleak": SimpleNamespace(BleakScanner=Scanner)}
        ):
            asyncio.run(radios.bluetooth("hci1", store, stop))
        self.assertEqual(params["scanning_mode"], "passive")
        self.assertEqual(params["bluez"]["adapter"], "hci1")
        self.assertEqual(store.snapshot()["targets"][0]["heightRef"], "agl")

    def test_concurrent_radios(self):
        store = traffic.Store(["rid24", "rid5", "ble"], demo=True)
        barrier = threading.Barrier(3)

        def feed(name, freq):
            result = (("serial", "private-id"), {"latitude": 48, "longitude": 9})
            barrier.wait(timeout=3)
            for _ in range(100):
                store.rid(name, name, result, freq)

        threads = [
            threading.Thread(target=feed, args=args)
            for args in [("rid24", 2437), ("rid5", 5745), ("ble", None)]
        ]
        for worker in threads:
            worker.start()
        for worker in threads:
            worker.join(timeout=4)
        snapshot = store.snapshot()
        self.assertEqual(len(snapshot["targets"]), 1)
        self.assertEqual(len(snapshot["targets"][0]["sources"]), 3)
        self.assertEqual(
            [r["positions"] for r in snapshot["radios"].values()], [100] * 3
        )
        self.assertNotIn("private-id", str(snapshot))
