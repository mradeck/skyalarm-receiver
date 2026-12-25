"""Offline demo. Generates in-memory samples only. No radio or external feeds."""

import math
import struct

from . import decode


def pack(lat, lon, agl=False):
    identity = (b"\x02\x12SKYALARM-DEMO").ljust(25, b"\0")
    loc = bytearray(25)
    loc[:5] = bytes([0x12, 4 if agl else 0, 85, 20, 0])
    struct.pack_into(
        "<iiHHH", loc, 5, round(lat * 1e7), round(lon * 1e7), 3100, 3120, 2040
    )
    return b"\xf2\x19\x02" + identity + loc


def beacon(freq, payload):
    rt = struct.pack(
        "<BBHIHHb", 0, 0, 13, 0x28, freq, 0x0140 if freq >= 5000 else 0xC0, -52
    )
    header = (
        b"\x80\0\0\0" + bytes([255]) * 6 + bytes.fromhex("020000000001") * 2 + bytes(2)
    )
    info = bytes.fromhex("fa0bbc0d01") + payload
    return rt + header + bytes(12) + bytes([221, len(info)]) + info


def tick(store):
    if not store.demo:
        raise ValueError("Dedicated demo store required")
    now = store.clock()
    angle = now / 60
    payload = pack(48.138 + 0.003 * math.sin(angle), 11.583 + 0.002 * math.cos(angle))
    for name, f in [("rid24", 2437), ("rid5", 5745)]:
        mac, freq, result = decode.wifi(beacon(f, payload))
        store.status(name, "ok", tunedMHz=f)
        store.rid(name, mac, result, freq)
    store.status("ble", "ok")
    store.rid("ble", "demo", decode.bluetooth({"fffa": b"\x0d\0" + payload}))
    store.adsb(
        {
            "now": now,
            "aircraft": [
                {
                    "hex": "abc123",
                    "lat": 48.137 + 0.011 * math.sin(angle * 2),
                    "lon": 11.575 + 0.016 * math.cos(angle * 2),
                    "alt_baro": 2950,
                    "seen_pos": 0.2,
                    "gs": 95,
                    "track": (90 + math.degrees(angle * 2)) % 360,
                    "category": "A1",
                    "test": True,
                }
            ],
        }
    )
