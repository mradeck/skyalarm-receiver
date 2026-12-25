"""Build a local copy of SkyAlarm from an authorized checkout. Nothing is published."""

import argparse
import json
import shutil
from pathlib import Path


def hooks(html):
    """Small optional extension points for SkyAlarm 926e72f. Fail on source drift."""
    if "AV.station?.begin()" in html:
        return html

    def change(old, new):
        nonlocal html
        if html.count(old) != 1:
            raise ValueError(f"Unexpected SkyAlarm source near {old[:50]}")
        html = html.replace(old, new)

    for name in ("updateZonesOverlay", "updateWeatherOverlay"):
        signature = "async function " + name + "() {"
        change(signature, signature + "\n      if (AV.station?.localOnly) return;")
    change(
        "AV.tileL = L.tileLayer(s0.u",
        "if (!AV.station?.localOnly) AV.tileL = L.tileLayer(s0.u",
    )
    change(
        "AV.dipulL = L.tileLayer.wms(",
        "if (!AV.station?.localOnly) AV.dipulL = L.tileLayer.wms(",
    )
    change(
        "function avStartPoll() { avPoll(); }",
        "function avStartPoll() { AV.station?.begin(); avPoll(); }",
    )
    change(
        "async function avPoll() {",
        "async function avPoll() {\n      if (AV.station?.localOnly) return;",
    )
    change(
        "if (AV.health.mode === 'none') {",
        "if (!AV.station && AV.health.mode === 'none') {",
    )
    change(
        "avWarnSignal(AV.health.changedTo);   //",
        "if (!AV.station || AV.health.mode !== 'none') avWarnSignal(AV.health.changedTo);   //",
    )
    change(
        "const planes = Array.from(merged.values());",
        "const planes = Array.from(merged.values());\n        if (AV.station) { AV.station.cloud(planes); return; }",
    )
    change(
        "function avRenderStatus() {",
        "function avRenderStatus() {\n      if (AV.station) return AV.station.status();",
    )
    change(
        "function altAglFt(a) {",
        "function altAglFt(a) {\n      if (AV.station && (a.rid || a.conflict || a.stale || a.test || !Number.isFinite(AV.groundElevM))) return null;",
    )
    change(
        "if (!a.lat || !a.lon) return;",
        "if (!Number.isFinite(a.lat) || !Number.isFinite(a.lon)) return;",
    )
    change(
        "const clr = (isLow",
        "const clr = a.stale ? '#89949f' : a.rid ? '#13ceb6' : (isLow",
    )
    change(
        "m.bindPopup(info);",
        "m.bindPopup(AV.station && a.feeds ? AV.station.popup(a, dist) : info);",
    )
    change(
        "AV.trails[hex].push({ lat: a.lat, lon: a.lon, ts: now });",
        "if (!a.stale && (!a.observedAtMs || AV.trails[hex].at(-1)?.ts !== a.observedAtMs))\n          AV.trails[hex].push({ lat: a.lat, lon: a.lon, ts: a.observedAtMs || now });",
    )
    change(
        "function avCheckProx(planes) {",
        "function avCheckProx(planes) {\n      if (AV.station) planes = AV.station.eligible(planes);",
    )
    change(
        "return a.lat && a.lon && g != null",
        "return Number.isFinite(a.lat) && Number.isFinite(a.lon) && g != null",
    )
    change(
        "if (AV.alarmOn && AV.alarmMissCount + 1 < AV.ALARM_HOLD)",
        "if (AV.alarmOn && (AV.station ? AV.station.hold() : AV.alarmMissCount + 1 < AV.ALARM_HOLD))",
    )
    change(
        "if (near.length) {",
        "if (near.length) {\n        if (AV.station) AV.station.lastNear = performance.now();",
    )
    change(
        "source: a.source || 'ads-b'",
        "source: a.source || 'ads-b', observedAtMs: Number.isFinite(a.seen_pos) && Number.isFinite(d.now) ? (d.now < 1e11 ? d.now * 1000 : d.now) - a.seen_pos * 1000 : null",
    )
    return html


def build(src, leaflet, dst):
    if json.loads((leaflet / "package.json").read_text())["version"] != "1.9.4":
        raise ValueError("Use Leaflet 1.9.4")
    html = hooks((src / "skyalarm.html").read_text())
    html = html.replace(
        "https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.", "/leaflet."
    )
    html = html.replace(
        "</body>",
        '<script src="/receiver.js"></script><script src="/skyalarm-bridge.js"></script></body>',
    )
    dst.mkdir(parents=True, exist_ok=True)
    (dst / "skyalarm.html").write_text(html)
    for file in (
        "coordinate-tools.js",
        "manifest.json",
        "icon-192x192.png",
        "icon-512x512.png",
        "data/gcg2016v2023-cm.i16",
    ):
        (dst / file).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src / file, dst / file)
    for func in ("adsb", "ogn"):
        code = (src / "netlify" / "functions" / (func + ".js")).read_text()
        if func == "adsb" and "a.seen_pos" not in code:
            code = code.replace(
                "  return o;",
                "  if (fin(a.seen_pos) && a.seen_pos >= 0) o.seen_pos = a.seen_pos;\n  return o;",
            )
        (dst / (func + ".cjs")).write_text(code)
    for file in ("leaflet.js", "leaflet.css"):
        shutil.copyfile(leaflet / "dist" / file, dst / file)
    shutil.copyfile(leaflet / "LICENSE", dst / "leaflet-LICENSE.txt")
    shutil.copytree(leaflet / "dist" / "images", dst / "images", dirs_exist_ok=True)
    # This app is served from the Pi even without WAN. Never cache traffic,
    # other authenticated pages, or shell files under the public app's cache.
    (dst / "sw.js").write_text("self.addEventListener('fetch', () => {});\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("skyalarmpath", type=Path)
    parser.add_argument("--leaflet", type=Path, default=Path("node_modules/leaflet"))
    parser.add_argument("--out", type=Path, default=Path("dist"))
    args = parser.parse_args()
    build(args.skyalarmpath, args.leaflet, args.out)
