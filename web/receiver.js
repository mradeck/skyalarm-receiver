/* Same-origin SkyAlarm receiver client. Keep units at the interface explicit. */
(function (root) {
  "use strict";
  const finite = Number.isFinite;
  const labels = {
    "rid-wifi24": "2.4 GHz",
    "rid-wifi5": "5 GHz",
    "rid-wifi": "Wi-Fi",
    "rid-ble": "BLE",
    "adsb-local": "ADS-B",
  };
  function parse(doc, now = Date.now()) {
    if (
      doc?.version !== 1 ||
      !Array.isArray(doc.targets) ||
      !doc.radios ||
      typeof doc.demo !== "boolean" ||
      !finite(doc.generatedAtMs) ||
      now - doc.generatedAtMs > 5000 ||
      doc.generatedAtMs - now > 2000
    )
      throw Error("Invalid snapshot or clock");
    const rows = [];
    for (const t of doc.targets) {
      if (
        !t ||
        !finite(t.lat) ||
        !finite(t.lon) ||
        Math.abs(t.lat) > 90 ||
        Math.abs(t.lon) > 180 ||
        (!t.lat && !t.lon) ||
        !finite(t.observedAtMs) ||
        t.observedAtMs > doc.generatedAtMs + 1000 ||
        now - t.observedAtMs > 15000 ||
        !Array.isArray(t.sources) ||
        typeof t.key !== "string"
      )
        continue;
      const rid = t.kind === "drone";
      if (
        rid
          ? !/^rid:[a-z0-9]{1,32}$/i.test(t.key)
          : t.kind !== "aircraft" || !/^icao:[a-f0-9]{6}$/.test(t.key)
      )
        continue;
      const sources = t.sources.filter(
        (s) => typeof s === "string" && Object.hasOwn(labels, s),
      );
      if (!sources.length) continue;
      const agl = rid && t.heightRef === "agl" && finite(t.heightM);
      const test = doc.demo || t.test !== false;
      const stale = t.stale !== false || now - t.observedAtMs > 5000;
      const alt = rid ? t.heightM : t.pressureAltitudeM;
      rows.push({
        hex: rid ? t.key : t.key.slice(5),
        key: t.key,
        lat: t.lat,
        lon: t.lon,
        source: "receiver",
        category: rid
          ? "B6"
          : /^[A-D][0-7]$/.test(t.category)
            ? t.category
            : "",
        flight: rid
          ? "RID " + t.key.slice(-4).toUpperCase()
          : t.key.slice(5).toUpperCase(),
        rid,
        test,
        stale,
        observedAtMs: t.observedAtMs,
        feeds: sources.map((s) => labels[s]).join(" + "),
        heightM: finite(alt) ? alt : null,
        heightRef: rid
          ? agl
            ? "AGL"
            : t.heightRef === "takeoff"
              ? "START"
              : "?"
          : "BARO",
        alt_baro: !rid && finite(alt) ? alt / 0.3048 : null,
        track:
          finite(t.trackDeg) && t.trackDeg >= 0 && t.trackDeg < 360
            ? t.trackDeg
            : null,
        gs:
          finite(t.speedMps) && t.speedMps >= 0
            ? (t.speedMps * 3600) / 1852
            : null,
      });
    }
    return rows;
  }

  function merge(online, local, now, distanceKm) {
    const byId = new Map(online.map((a) => [a.hex.toLowerCase(), a]));
    for (const a of local) {
      const key = a.hex.toLowerCase(),
        previous = byId.get(key);
      if (!previous) {
        byId.set(key, a);
        continue;
      }
      if (a.test || a.stale) continue;
      const age = finite(previous.observedAtMs)
        ? now - previous.observedAtMs
        : NaN;
      const km = distanceKm(previous.lat, previous.lon, a.lat, a.lon);
      if (
        km > 3 ||
        (finite(age) &&
          Math.abs(a.observedAtMs - previous.observedAtMs) > 15000)
      ) {
        byId.set("local:" + key, { ...a, hex: "local:" + key, conflict: true });
      } else {
        const newer = previous.observedAtMs > a.observedAtMs ? previous : a;
        byId.set(key, {
          ...newer,
          feeds:
            a.feeds + " + " + (previous.source === "ogn" ? "OGN" : "Online"),
        });
      }
    }
    return [...byId.values()];
  }

  function poll(onUpdate) {
    let closed = false,
      timer,
      last = 0,
      controller;
    async function read() {
      const start = Date.now();
      let doc = null,
        rows = [];
      controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 900);
      try {
        const r = await fetch("/api/v1/traffic", {
          signal: controller.signal,
          cache: "no-store",
        });
        if (!r.ok) throw Error("Offline");
        const next = await r.json();
        if (next.generatedAtMs < last) throw Error("Out of order");
        rows = parse(next);
        last = next.generatedAtMs;
        doc = next;
      } catch {
        last = 0;
      } finally {
        clearTimeout(timeout);
      }
      if (!closed) {
        timer = setTimeout(read, Math.max(100, 1000 - (Date.now() - start)));
        onUpdate(doc, rows);
      }
    }
    read();
    return () => {
      closed = true;
      clearTimeout(timer);
      controller?.abort();
    };
  }
  root.SkyReceiver = { parse, merge, poll };
})(globalThis);
