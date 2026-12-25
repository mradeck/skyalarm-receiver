"""Position-only, in-memory traffic store. All timestamps in seconds internally."""

import math
import re
import secrets
import threading
import time

FRESH = 5
EXPIRE = 15


def number(value):
    return type(value) in (float, int) and abs(value) < 1e15 and math.isfinite(value)


def coordinates(lat, lon):
    return (
        number(lat)
        and number(lon)
        and abs(lat) <= 90
        and abs(lon) <= 180
        and (lat != 0 or lon != 0)
    )


def aircraft(doc, now):
    stamp = doc.get("now") if isinstance(doc, dict) else None
    if (
        not number(stamp)
        or not -1 <= now - stamp <= FRESH
        or not isinstance(doc.get("aircraft"), list)
    ):
        raise ValueError("Invalid or stale readsb snapshot")
    result = {}
    for a in doc["aircraft"]:
        if not isinstance(a, dict):
            continue
        code, age = a.get("hex"), a.get("seen_pos")
        if not isinstance(code, str) or not re.fullmatch(r"[a-fA-F0-9]{6}", code):
            continue
        if not number(age) or age < 0 or now - stamp + age > EXPIRE:
            continue
        lat, lon = a.get("lat"), a.get("lon")
        if not coordinates(lat, lon) or a.get("alt_baro") == "ground":
            continue
        key = "icao:" + code.lower()
        baro, geo, gs, track = (
            a.get(k) for k in ("alt_baro", "alt_geom", "gs", "track")
        )
        category = a.get("category")
        target = dict(
            key=key,
            kind="aircraft",
            lat=lat,
            lon=lon,
            sources=["adsb-local"],
            observedAtMs=round((stamp - age) * 1000),
            pressureAltitudeM=round(baro * 0.3048, 2) if number(baro) else None,
            geometricAltitudeM=round(geo * 0.3048, 2) if number(geo) else None,
            speedMps=round(gs * 1852 / 3600, 2) if number(gs) and gs >= 0 else None,
            trackDeg=track if number(track) and 0 <= track < 360 else None,
            category=category
            if isinstance(category, str) and re.fullmatch("[A-D][0-7]", category)
            else None,
            test=bool(a.get("test") or a.get("simulated")),
        )
        if key not in result or target["observedAtMs"] > result[key]["observedAtMs"]:
            result[key] = target
    return result


class Store:
    def __init__(self, names, demo=False, clock=time.time):
        self.clock = clock
        self.demo = demo
        self.lock = threading.RLock()
        self.health = {name: dict(state="starting", positions=0) for name in names}
        self.addresses = {}
        self.sessions = {}
        self.planes = {}
        self.last_file = 0

    def status(self, name, state, **fields):
        with self.lock:
            self.health[name].update(
                state=state, checkedAtMs=round(self.clock() * 1000), **fields
            )

    def adsb(self, doc):
        now = self.clock()
        data = aircraft(doc, now)
        with self.lock:
            if doc["now"] < self.last_file and self.last_file <= now + 1:
                raise ValueError("Older readsb snapshot")
            self.last_file = doc["now"]
            self.planes = data
            self.status(
                "adsb",
                "ok",
                positions=len(data),
                lastPositionMs=max(
                    (x["observedAtMs"] for x in data.values()), default=None
                ),
            )

    def _expire(self, now):
        for table in (self.addresses, self.sessions):
            for key, entry in list(table.items()):
                if not 0 <= now - entry["at"] < 60:
                    del table[key]

    def rid(self, radio, mac, result, freq=None):
        if not result:
            return
        identity, pos = result
        source = "ble" if radio == "ble" else "wifi"
        address = (source, mac)
        if source == "wifi" and freq:
            source = "wifi5" if freq >= 5000 else "wifi24"
        with self.lock:
            now = self.clock()
            if len(self.addresses) >= 2048 or len(self.sessions) >= 2048:
                self._expire(now)
            if identity:
                if address not in self.addresses and len(self.addresses) >= 2048:
                    return
                self.addresses[address] = {"id": identity, "at": now}
            link = self.addresses.get(address)
            if not link or not 0 <= now - link["at"] < 60 or not pos:
                return
            lat, lon = pos.get("latitude"), pos.get("longitude")
            if not coordinates(lat, lon):
                return
            ident = link["id"]
            session = self.sessions.get(ident)
            if not session or not 0 <= now - session["at"] < 60:
                if len(self.sessions) >= 2048:
                    return
                session = self.sessions[ident] = dict(
                    key="rid:" + secrets.token_hex(6), sources={}
                )
            session["at"] = now
            session["sources"]["rid-" + source] = now
            height = pos.get("height_m")
            ref = {"AGL": "agl", "Above Takeoff": "takeoff"}.get(pos.get("height_type"))
            heading = pos.get("heading")
            session["target"] = dict(
                key=session["key"],
                kind="drone",
                lat=lat,
                lon=lon,
                observedAtMs=round(now * 1000),
                heightM=height,
                heightRef=ref if height is not None and ref else "unknown",
                speedMps=pos.get("ground_speed"),
                trackDeg=heading if number(heading) and 0 <= heading < 360 else None,
                test=self.demo,
            )
            health = self.health[radio]
            health["positions"] += 1
            health["lastPositionMs"] = round(now * 1000)
            if radio != "ble":
                health["receivedMHz"] = freq

    def snapshot(self):
        with self.lock:
            now = self.clock()
            self._expire(now)
            ms = round(now * 1000)
            radios = {k: v.copy() for k, v in self.health.items()}
            for value in radios.values():
                if (
                    value["state"] in ("ok", "degraded")
                    and not -1000 <= ms - value["checkedAtMs"] <= 5000
                ):
                    value["state"] = "timeout"
            targets = []
            for session in self.sessions.values():
                sources = sorted(
                    k for k, t in session["sources"].items() if now - t <= EXPIRE
                )
                targets.append(dict(session["target"], sources=sources))
            targets.extend(self.planes.values())
            rows = []
            for row in targets:
                age = ms - row["observedAtMs"]
                if -1000 <= age <= EXPIRE * 1000:
                    rows.append(
                        dict(
                            row, stale=age > FRESH * 1000, test=self.demo or row["test"]
                        )
                    )
            return dict(
                version=1, generatedAtMs=ms, demo=self.demo, radios=radios, targets=rows
            )
