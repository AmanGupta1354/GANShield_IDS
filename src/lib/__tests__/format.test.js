import { test } from "node:test";
import assert from "node:assert/strict";
import { displayLabel, fmtNum, fmtPct, na, parseTs } from "../format.js";

const NOON_UTC = Date.UTC(2026, 11, 5, 12, 0, 0);

test("parseTs treats a zone-less timestamp as UTC", () => {
  assert.equal(parseTs("2026-12-05T12:00:00"), NOON_UTC);
  assert.equal(parseTs("2026-12-05T12:00:00.000000"), NOON_UTC);
});

test("parseTs keeps explicit zones, including negative offsets", () => {
  assert.equal(parseTs("2026-12-05T12:00:00Z"), NOON_UTC);
  assert.equal(parseTs("2026-12-05T12:00:00+00:00"), NOON_UTC);
  assert.equal(parseTs("2026-12-05T17:30:00+05:30"), NOON_UTC);
  assert.equal(parseTs("2026-12-05T07:00:00-05:00"), NOON_UTC);
});

test("parseTs returns null for missing or invalid input", () => {
  assert.equal(parseTs(null), null);
  assert.equal(parseTs(""), null);
  assert.equal(parseTs("not a date"), null);
});

test("fmtPct formats ratios and handles missing values", () => {
  assert.equal(fmtPct(0.5), "50.0%");
  assert.equal(fmtPct(0.12345, 2), "12.35%");
  assert.equal(fmtPct(0), "0.0%");
  assert.equal(fmtPct(null), "N/A");
  assert.equal(fmtPct(NaN), "N/A");
});

test("fmtNum formats numbers and handles missing values", () => {
  assert.equal(fmtNum(0), (0).toLocaleString());
  assert.equal(fmtNum(1234567), (1234567).toLocaleString());
  assert.equal(fmtNum(undefined), "N/A");
});

test("na falls back for empty values and applies the formatter otherwise", () => {
  assert.equal(na(null), "N/A");
  assert.equal(na(""), "N/A");
  assert.equal(na(0), 0);
  assert.equal(na(0.25, fmtPct), "25.0%");
});

test("displayLabel marks suspicious verdicts and handles missing labels", () => {
  assert.equal(displayLabel({ label: "Bot" }), "Bot");
  assert.equal(displayLabel({ label: "Bot", suspicious: true }), "Suspicious (Bot)");
  assert.equal(displayLabel({ label: "" }), "N/A");
  assert.equal(displayLabel(null), "N/A");
});
