/* Loaded only in the local build after the SkyAlarm script. */
(function () {
  "use strict";
  const params = new URLSearchParams(location.search);
  const mode = ["online", "hybrid"].includes(params.get("mode"))
    ? params.get("mode")
    : "local";
  const en = () => LANG === "en";
  const tr = (de, english) => (en() ? english : de);
  const control = document.createElement("select");
  control.setAttribute("aria-label", "Quelle / Source");
  control.className = "av-lang";
  for (const [key, text] of [
    ["local", tr("Lokal", "Local")],
    ["hybrid", "Hybrid"],
    ["online", "Online"],
  ]) {
    control.add(new Option(text, key, false, key === mode));
  }
  control.onchange = () => {
    params.set("mode", control.value);
    location.search = params.toString();
  };
  $("av-topbar").insertBefore(control, $("av-stat"));
  if (mode === "online") return;

  const localOnly = mode === "local";
  if (localOnly) {
    AV.zonesOn = false;
    AV.radiusIntroShown = true;
    for (const id of [
      "av-zones",
      "av-style",
      "av-radar",
      "status-overlay",
      "zones-overlay",
    ])
      $(id).style.display = "none";
    $("alarm-map").style.background = "#112941";
  }
  const panel = document.createElement("div");
  panel.style.cssText =
    "max-height:28vh;overflow:auto;background:#0d2439ef;color:#d9ecf6;text-align:center;padding:6px;font-size:12px;line-height:1.55";
  const health = document.createElement("div"),
    near = document.createElement("div");
  const link = document.createElement("a");
  link.href = "/";
  link.textContent = tr("Empfänger", "Receiver");
  link.style.color = "#66e2d5";
  const distances = document.createElement("div");
  panel.append(link, health, near, distances);
  $("av-bars").append(panel);
  const muted = new Set();
  let remote = [],
    received = [],
    doc = null,
    remoteAt = 0,
    stop,
    hadData = false;
  const fresh = (a) =>
    !a.stale &&
    !a.conflict &&
    !a.test &&
    (!a.observedAtMs ||
      (Date.now() - a.observedAtMs <= 5000 &&
        Date.now() - a.observedAtMs >= -2000));
  const dist = (a) => avDist(AV.lat, AV.lon, a.lat, a.lon);
  function paint() {
    if (AV.lat == null || !AV.map) return;
    const now = Date.now();
    const cloud =
      now - remoteAt <= 12000
        ? remote.filter((a) => !a.observedAtMs || now - a.observedAtMs <= 15000)
        : [];
    const local = received
      .filter((a) => now - a.observedAtMs <= 15000 && dist(a) <= AV.SCAN_KM)
      .map((a) => ({ ...a, stale: a.stale || now - a.observedAtMs > 5000 }));
    const tracks = SkyReceiver.merge(cloud, local, now, avDist);
    AV.lastPlanes = tracks;
    avUpdateMarkers(tracks);
    avCheckProx(tracks);
    near.replaceChildren();
    for (const a of local.filter(
      (a) => a.rid && fresh(a) && dist(a) < AV.RADIUS_KM,
    )) {
      const row = document.createElement("div");
      row.style.color = muted.has(a.key) ? "#a6b6c4" : "#ffce70";
      row.textContent = muted.has(a.key)
        ? ""
        : a.flight +
          " · " +
          dist(a).toFixed(2) +
          " km " +
          tr("horizontal", "horizontal") +
          " ";
      const button = document.createElement("button");
      button.textContent = muted.has(a.key)
        ? a.flight + " " + tr("einblenden", "show")
        : tr("Eigene Drohne", "My drone");
      button.onclick = () => {
        muted.has(a.key) ? muted.delete(a.key) : muted.add(a.key);
        paint();
      };
      row.append(button);
      near.append(row);
    }
    distances.textContent = local
      .slice()
      .sort((a, b) => dist(a) - dist(b))
      .slice(0, 4)
      .map(
        (a) =>
          a.flight +
          " " +
          dist(a).toFixed(2) +
          " km" +
          (a.stale ? " · " + tr("alt", "stale") : ""),
      )
      .join("  ·  ");
    AV.station.status();
  }
  AV.station = {
    localOnly,
    lastNear: -Infinity,
    begin() {
      if (stop) stop();
      remote = [];
      received = [];
      doc = null;
      stop = SkyReceiver.poll((snapshot, rows) => {
        doc = snapshot;
        received = rows;
        paint();
      });
    },
    cloud(planes) {
      remote = planes;
      remoteAt = Date.now();
      paint();
    },
    eligible(planes) {
      return planes.filter((a) => !a.rid && fresh(a));
    },
    hold() {
      return (
        performance.now() - this.lastNear < 10000 &&
        !!AV.lastPlanes?.some((a) => !a.rid && fresh(a))
      );
    },
    status() {
      const radios = Object.entries(doc?.radios || {});
      const usable = radios.some(([, r]) =>
        ["ok", "degraded"].includes(r.state),
      );
      const cloud =
        !localOnly &&
        Date.now() - remoteAt <= 12000 &&
        ["ok", "adsb_missing", "ogn_missing"].includes(AV.health?.mode);
      const issues =
        !usable ||
        radios.some(([, r]) => r.state !== "ok") ||
        (!localOnly && AV.health?.mode !== "ok");
      const status = $("av-stat");
      if (!AV.alarmOn) {
        status.className = "av-stat " + (issues ? "degraded" : "watch");
        status.textContent = doc?.demo
          ? tr("TESTDATEN", "DEMO")
          : !usable && !cloud
            ? tr("Keine Daten", "No data")
            : issues
              ? tr("Eingeschränkt", "Degraded")
              : tr("Empfang", "Receiving");
      }
      if (hadData && !usable && !cloud && !doc?.demo) avWarnSignal("none");
      hadData = !!((usable && !doc?.demo) || cloud);
      const parts = radios.map(
        ([name, r]) => name + " " + (r.state === "ok" ? "✓" : r.state),
      );
      if (!doc)
        parts.push(
          tr(
            "Pi nicht erreichbar oder Uhrzeit falsch",
            "Pi unavailable or clock mismatch",
          ),
        );
      if (!localOnly) parts.push("Cloud " + (AV.health?.mode || "…"));
      else
        parts.push(
          tr("Ohne Karten, Geozonen und Wetter", "No tiles, zones or weather"),
        );
      if (!Number.isFinite(AV.groundElevM))
        parts.push(
          tr(
            "Keine Geländehöhe · Höhenalarm aus",
            "No terrain · altitude alarm off",
          ),
        );
      health.textContent = parts.join(" · ");
      avLayoutBars();
      const zoom = document.querySelector(
        "#alarm-map .leaflet-top.leaflet-left",
      );
      if (zoom)
        zoom.style.top =
          $("av-topbar").offsetHeight + $("av-bars").offsetHeight + "px";
    },
    popup(a, km) {
      const label = [a.flight || a.hex, a.feeds, km.toFixed(2) + " km"];
      if (Number.isFinite(a.heightM))
        label.push(Math.round(a.heightM) + " m " + a.heightRef);
      if (a.observedAtMs)
        label.push(
          Math.max(0, Math.round((Date.now() - a.observedAtMs) / 1000)) + " s",
        );
      if (a.stale) label.push(tr("veraltet", "stale"));
      if (a.conflict)
        label.push(tr("Positionskonflikt", "conflicting position"));
      if (a.test) label.push("TEST");
      return label.map(escapeHtml).join(" · ");
    },
  };
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && AV.lat != null) {
      AV.station.begin();
      paint();
    }
  });
})();
