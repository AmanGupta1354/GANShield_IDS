import { test } from "node:test";
import assert from "node:assert/strict";
import { RANGES, buildTraffic } from "../traffic.js";

// 12:30:30 UTC — mid-minute, so bucket edges are unambiguous.
const NOW = Date.UTC(2026, 11, 5, 12, 30, 30);
const iso = (ms) => new Date(ms).toISOString();

test("returns one zeroed row per bucket for each range", () => {
  for (const key of Object.keys(RANGES)) {
    const rows = buildTraffic([], key, NOW);
    assert.equal(rows.length, RANGES[key].buckets);
    assert.ok(rows.every((r) => r.flows === 0 && r.attacks === 0));
  }
});

test("hour range puts events in per-minute buckets, newest last", () => {
  const events = [
    { timestamp: iso(NOW), is_attack: true },
    { timestamp: iso(NOW - 10_000), is_attack: false },
    { timestamp: iso(NOW - 60_000), is_attack: false },
    { timestamp: iso(NOW - 59 * 60_000), is_attack: true },
  ];
  const rows = buildTraffic(events, "hour", NOW);
  assert.deepEqual(
    { flows: rows[59].flows, attacks: rows[59].attacks },
    { flows: 2, attacks: 1 },
  );
  assert.equal(rows[58].flows, 1);
  assert.deepEqual({ flows: rows[0].flows, attacks: rows[0].attacks }, { flows: 1, attacks: 1 });
});

test("day range buckets by hour", () => {
  const events = [
    { timestamp: iso(NOW - 5 * 60_000), is_attack: false },
    { timestamp: iso(NOW - 3 * 3_600_000), is_attack: true },
  ];
  const rows = buildTraffic(events, "day", NOW);
  assert.equal(rows[23].flows, 1);
  assert.equal(rows[20].attacks, 1);
});

test("drops events outside the window and unparseable timestamps", () => {
  const events = [
    { timestamp: iso(NOW - 2 * 3_600_000), is_attack: true },
    { timestamp: iso(NOW + 5 * 60_000), is_attack: true },
    { timestamp: "garbage", is_attack: true },
    { timestamp: null, is_attack: true },
  ];
  const rows = buildTraffic(events, "hour", NOW);
  assert.equal(rows.reduce((n, r) => n + r.flows, 0), 0);
});

test("accepts the backend's zone-less UTC timestamps", () => {
  const rows = buildTraffic([{ timestamp: "2026-12-05T12:30:00", is_attack: false }], "hour", NOW);
  assert.equal(rows[59].flows, 1);
});
