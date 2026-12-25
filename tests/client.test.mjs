import { test } from "node:test";
import assert from "node:assert/strict";
import "../web/receiver.js";
const { parse, merge } = globalThis.SkyReceiver;
const now = 100000;
const plane = {
  key: "icao:abc123",
  lat: 0,
  lon: 9,
  observedAtMs: now,
  kind: "aircraft",
  pressureAltitudeM: 304.8,
  speedMps: 46.3,
  stale: false,
  test: false,
  sources: ["adsb-local"],
};
const drone = {
  ...plane,
  key: "rid:abc123",
  kind: "drone",
  sources: ["rid-wifi5"],
  heightRef: "takeoff",
  heightM: 20,
};
const doc = {
  version: 1,
  demo: false,
  generatedAtMs: now,
  targets: [plane, drone],
  radios: {},
};
test("feet, knots and takeoff height stay distinct", () => {
  const [a, d] = parse(doc, now);
  assert.equal(a.alt_baro, 1000);
  assert.equal(a.gs, 90);
  assert.equal(d.alt_baro, null);
  assert.equal(d.heightRef, "START");
  assert.equal(d.feeds, "5 GHz");
  assert.notEqual(a.hex, d.hex);
});
test("stale snapshots and invalid rows", () => {
  assert.throws(() => parse(doc, now + 6000));
  assert.throws(() => parse(doc, now - 3000));
  const targets = [
    { ...drone, lat: 99 },
    { ...plane, observedAtMs: now - 16000 },
    { ...plane, key: "icao:bad<script>" },
    { ...drone, observedAtMs: now - 6000 },
  ];
  const rows = parse({ ...doc, targets }, now);
  assert.equal(rows.length, 1);
  assert.ok(rows[0].stale);
});
test("test data never overwrite a live target", () => {
  const rows = parse({ ...doc, demo: true }, now);
  assert.ok(rows.every((a) => a.test));
  const online = { hex: "abc123", lat: 0, lon: 9 };
  const combined = merge([online], rows, now, () => 0);
  assert.equal(combined[0], online);
  assert.equal(combined.length, 2);
});
test("merge compatible aircraft and separate conflicts", () => {
  const rows = parse(doc, now);
  const online = { hex: "ABC123", lat: 0, lon: 9 };
  assert.equal(merge([online], rows, now, () => 0).length, 2);
  const conflict = merge([online], rows, now, () => 15);
  assert.equal(conflict.length, 3);
  assert.ok(conflict.some((a) => a.conflict));
});
