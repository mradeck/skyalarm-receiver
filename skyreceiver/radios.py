"""Independent receiver workers. Only dedicated, preconfigured monitor PHYs."""

import asyncio
import json
import re
import socket
import subprocess
import threading
import time
from pathlib import Path

from . import decode


def validate(config):
    if not isinstance(config, dict) or set(config) - {"wifi", "ble_adapter", "readsb"}:
        raise ValueError("Unexpected configuration")
    if not isinstance(config.get("wifi", []), list):
        raise ValueError("wifi must be a list")
    names = []
    for spec in config.get("wifi", []):
        if not isinstance(spec, dict) or set(spec) - {
            "interface",
            "frequencies_mhz",
            "dwell_ms",
        }:
            raise ValueError("Invalid Wi-Fi settings")
        name = spec.get("interface")
        if (
            not isinstance(name, str)
            or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,14}", name)
            or name in names + ["adsb", "ble"]
        ):
            raise ValueError("Expected distinct monitor interfaces")
        names.append(name)
        channels = spec.get("frequencies_mhz")
        if (
            not isinstance(channels, list)
            or not channels
            or not all(
                type(f) is int
                and (f in range(2412, 2473, 5) or f in range(5150, 5826, 5))
                for f in channels
            )
            or len(channels) != len(set(channels))
        ):
            raise ValueError("Invalid frequency list (MHz)")
        dwell = spec.get("dwell_ms", 250)
        if type(dwell) is not int or not 100 <= dwell <= 5000:
            raise ValueError("Invalid dwell_ms")
    if "ble_adapter" in config:
        if not isinstance(config["ble_adapter"], str) or not re.fullmatch(
            r"hci[0-9]+", config["ble_adapter"]
        ):
            raise ValueError("Expected hci device")
        names.append("ble")
    if "readsb" in config:
        if (
            not isinstance(config["readsb"], str)
            or not Path(config["readsb"]).is_absolute()
        ):
            raise ValueError("Absolute aircraft.json path required")
        names.append("adsb")
    if not names:
        raise ValueError("No inputs configured")
    return names


def iw(*args):
    return subprocess.run(
        ["iw", *args], capture_output=True, check=True, text=True, timeout=2
    ).stdout


def allowed(phy_info):
    # NO-IR permits listening only. Never initiate radiation. Skip radar/DFS.
    return {
        int(f)
        for f, flags in re.findall(r"\*\s+(\d+) MHz \[\d+\]([^\n]*)", phy_info)
        if not re.search(r"disabled|radar|DFS|no 20\s*MHz", flags, re.I)
    }


def phy_for(name, listing):
    """Refuse a second interface sharing a PHY, even if it is currently idle."""
    for phy, body in re.findall(r"phy#(\d+)(.*?)(?=phy#|\Z)", listing, re.S):
        names = re.findall(r"^\s*Interface\s+(\S+)", body, re.M)
        if names == [name] and re.search(r"^\s*type monitor\s*$", body, re.M):
            return "phy" + phy
    raise ValueError("Expected a dedicated monitor PHY")


def current(name):
    result = iw("dev", name, "info")
    match = re.search(r"channel\s+\d+\s+\((\d+) MHz\)", result)
    if not match or not re.search(r"^\s*type monitor\s*$", result, re.M):
        raise ValueError("Frequency unavailable")
    return int(match[1])


def tune(name, freq):
    iw("dev", name, "set", "freq", str(freq), "HT20")
    if current(name) != freq:
        raise ValueError("Driver did not confirm frequency")


def listen(spec, store, stop):
    name = spec["interface"]
    phy = phy_for(name, iw("dev"))
    plan = spec["frequencies_mhz"]
    permitted = allowed(iw("phy", phy, "info"))
    active = [f for f in plan if f in permitted]
    rejected = [f for f in plan if f not in permitted]
    store.status(name, "starting", rejectedMHz=rejected, tunedMHz=None)
    if not active:
        raise ValueError("No permitted frequency")
    with socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(3)) as radio:
        radio.bind((name, 0))
        confirmed = None
        while not stop.is_set():
            for freq in active.copy():
                if stop.is_set():
                    return
                try:
                    if confirmed != freq:
                        tune(name, freq)
                    elif current(name) != freq:
                        raise ValueError("Lost frequency")
                    confirmed = freq
                except (ValueError, subprocess.SubprocessError):
                    rejected.append(freq)
                    active.remove(freq)
                    confirmed = None
                    store.status(
                        name,
                        "degraded" if active else "error",
                        rejectedMHz=list(rejected),
                        tunedMHz=None,
                    )
                    if not active:
                        raise ValueError("Tuning failed")
                    continue
                store.status(
                    name,
                    "degraded" if rejected else "ok",
                    tunedMHz=freq,
                    rejectedMHz=list(rejected),
                    error=None,
                )
                end = time.monotonic() + (
                    spec.get("dwell_ms", 250) / 1000 if len(active) > 1 else 1
                )
                while not stop.is_set():
                    left = end - time.monotonic()
                    if left <= 0:
                        break
                    radio.settimeout(min(left, 0.25))
                    try:
                        packet = radio.recv(65535)
                    except TimeoutError:
                        continue
                    item = decode.wifi(packet)
                    if item:
                        mac, observed, data = item
                        store.rid(name, mac, data, observed)


async def bluetooth(adapter, store, stop):
    from bleak import BleakScanner

    def callback(device, advertisement):
        store.rid("ble", device.address, decode.bluetooth(advertisement.service_data))

    # Service Data (16-bit UUID), little-endian 0xFFFA.
    async with BleakScanner(
        callback,
        scanning_mode="passive",
        bluez={"adapter": adapter, "or_patterns": [(0, 0x16, b"\xfa\xff")]},
    ):
        while not stop.is_set():
            if not Path("/sys/class/bluetooth", adapter).exists():
                raise OSError("BLE controller disconnected")
            store.status("ble", "ok", error=None)
            await asyncio.sleep(1)


def readsb(path, store, stop):
    while not stop.is_set():
        with open(path, "rb") as source:
            data = source.read(8 * 1024 * 1024 + 1)
        if len(data) > 8 * 1024 * 1024:
            raise ValueError("Oversized input")
        store.adsb(json.loads(data))
        stop.wait(1)


def supervise(name, run, store, stop):
    while not stop.is_set():
        try:
            run()
        except Exception as exc:
            # Never include arbitrary radio content or addresses in status/logs.
            store.status(name, "error", error=type(exc).__name__, tunedMHz=None)
            stop.wait(1 if name == "adsb" else 5)


def start(config, store, stop):
    workers = {
        spec["interface"]: lambda s=spec: listen(s, store, stop)
        for spec in config.get("wifi", [])
    }
    if "ble_adapter" in config:
        workers["ble"] = lambda: asyncio.run(
            bluetooth(config["ble_adapter"], store, stop)
        )
    if "readsb" in config:
        workers["adsb"] = lambda: readsb(config["readsb"], store, stop)
    threads = []
    for name, run in workers.items():
        thread = threading.Thread(
            name=name, target=supervise, args=(name, run, store, stop), daemon=True
        )
        thread.start()
        threads.append(thread)
    return threads
