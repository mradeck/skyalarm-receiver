"use strict";
const el = (id) => document.getElementById(id);
const form = document.querySelector("form");
const canvas = document.querySelector("canvas");
let center,
  latest,
  lastRows = [];
function item(tag, text, parent) {
  const node = document.createElement(tag);
  node.textContent = text;
  parent.append(node);
  return node;
}
function draw(rows) {
  const scale = devicePixelRatio,
    w = canvas.clientWidth,
    h = canvas.clientHeight;
  canvas.width = w * scale;
  canvas.height = h * scale;
  const ctx = canvas.getContext("2d");
  ctx.scale(scale, scale);
  const x = w / 2,
    y = h / 2,
    r = y - 21;
  ctx.font = "12px system-ui";
  ctx.textAlign = "center";
  ctx.strokeStyle = "#30516f";
  for (let i = 1; i <= 4; i++) {
    ctx.beginPath();
    ctx.arc(x, y, (r * i) / 4, 0, Math.PI * 2);
    ctx.stroke();
  }
  ctx.beginPath();
  ctx.moveTo(x - r, y);
  ctx.lineTo(x + r, y);
  ctx.moveTo(x, y - r);
  ctx.lineTo(x, y + r);
  ctx.stroke();
  ctx.fillStyle = "#bad0e4";
  ctx.fillText("N", x, 15);
  if (!center) {
    ctx.fillText("Bitte Standort setzen", x, y - 9);
    el("scale").textContent = "";
    return;
  }
  const radius = Math.max(
    2,
    Math.ceil(Math.max(0, ...rows.map((a) => a.km)) / 2) * 2,
  );
  el("scale").textContent = "Radius " + radius + " km";
  ctx.fillStyle = "white";
  ctx.beginPath();
  ctx.arc(x, y, 3, 0, 7);
  ctx.fill();
  for (const a of rows) {
    const px = x + (r * a.dx) / radius,
      py = y - (r * a.dy) / radius;
    ctx.fillStyle = a.stale ? "#8597ac" : a.rid ? "#52e7c7" : "#86bdff";
    ctx.save();
    ctx.translate(px, py);
    if (a.rid || a.track == null) {
      ctx.beginPath();
      ctx.arc(0, 0, 5, 0, 7);
      ctx.fill();
    } else {
      ctx.rotate((a.track * Math.PI) / 180);
      ctx.fill(
        new Path2D(
          "M0 -10L3 -1L10 3V5L2 3L1 8L4 10H-4L-1 8L-2 3L-10 5V3L-3 -1Z",
        ),
      );
    }
    ctx.restore();
    ctx.fillText(a.flight, px, py - 12);
  }
}
function render(doc, rows) {
  latest = doc;
  lastRows = rows;
  if (doc?.demo && !center) {
    center = [48.137, 11.575];
    form.lat.value = center[0];
    form.lon.value = center[1];
  }
  const health = Object.entries(doc?.radios || {});
  const bad = health.filter(([, a]) => a.state !== "ok").length;
  el("state").textContent = !doc
    ? "OFFLINE"
    : doc.demo
      ? "DEMO · TESTDATEN"
      : bad
        ? "EMPFANG GESTÖRT"
        : "AKTIV";
  el("state").className = !doc || bad || doc.demo ? "warn" : "";
  el("clock").textContent = doc
    ? new Date(doc.generatedAtMs).toLocaleTimeString("de-DE")
    : "–";
  el("radios").replaceChildren();
  for (const [key, a] of health) {
    const card = item("article", "", el("radios"));
    if (a.state !== "ok") card.className = "warn";
    item(
      "b",
      key === "adsb" ? "ADS-B" : key === "ble" ? "Bluetooth LE" : key,
      card,
    );
    item(
      "strong",
      a.state !== "ok"
        ? a.state
        : a.tunedMHz
          ? a.tunedMHz + " MHz"
          : key === "adsb"
            ? "1090 MHz"
            : "BLE",
      card,
    );
    item(
      "span",
      a.positions +
        (key === "adsb"
          ? a.positions === 1
            ? " Ziel"
            : " Ziele"
          : a.positions === 1
            ? " Position"
            : " Positionen"),
      card,
    );
    if (a.rejectedMHz?.length)
      item("p", "Abgelehnt: " + a.rejectedMHz.join(", ") + " MHz", card);
  }
  for (const a of rows)
    if (center) {
      a.dx =
        (((a.lon - center[1] + 540) % 360) - 180) *
        111.32 *
        Math.cos((center[0] * Math.PI) / 180);
      a.dy = (a.lat - center[0]) * 111.32;
      a.km = Math.hypot(a.dx, a.dy);
    }
  if (center) rows.sort((a, b) => a.km - b.km);
  draw(rows);
  el("count").textContent =
    rows.length + " Position" + (rows.length === 1 ? "" : "en");
  const list = el("traffic");
  list.replaceChildren();
  if (!rows.length)
    item(
      "p",
      doc
        ? "Keine aktuellen Positionen."
        : "Keine aktuellen Daten. Dienst und Uhrzeit prüfen.",
      list,
    );
  for (const a of rows) {
    const row = item("div", "", list);
    row.className = "row" + (a.rid ? " drone" : "") + (a.stale ? " old" : "");
    const title = item("div", "", row);
    item(
      "b",
      (a.rid ? "Drohne " : "Flugzeug ") + a.flight + (a.test ? " · TEST" : ""),
      title,
    );
    item("strong", center ? a.km.toFixed(2) + " km" : "–", title);
    const sub = item("div", "", row);
    item("span", a.feeds, sub);
    item(
      "span",
      (a.heightM == null ? "–" : Math.round(a.heightM) + " m " + a.heightRef) +
        " · " +
        Math.max(0, Math.round((Date.now() - a.observedAtMs) / 1000)) +
        " s" +
        (a.stale ? " · veraltet" : ""),
      sub,
    );
  }
}
form.onsubmit = (e) => {
  e.preventDefault();
  center = [form.lat.valueAsNumber, form.lon.valueAsNumber];
  render(latest, lastRows);
};
new ResizeObserver(() => draw(lastRows)).observe(canvas);
SkyReceiver.poll(render);
