import { test } from "node:test";
import assert from "node:assert/strict";
import { parsePorts, samePorts } from "../ports.js";

test("parsePorts accepts commas or spaces, dedupes and sorts", () => {
  assert.deepEqual(parsePorts("8080, 8000 443,8000"), { ports: [443, 8000, 8080] });
});

test("parsePorts rejects empty, out-of-range and non-numeric input", () => {
  assert.ok(parsePorts("").error);
  assert.ok(parsePorts("0").error);
  assert.ok(parsePorts("65536").error);
  assert.ok(parsePorts("80, http").error);
  assert.ok(parsePorts("8.5").error);
  const many = Array.from({ length: 21 }, (_, i) => i + 1).join(",");
  assert.ok(parsePorts(many).error);
});

test("samePorts compares sorted lists", () => {
  assert.ok(samePorts([80, 443], [80, 443]));
  assert.ok(!samePorts([80], [80, 443]));
});
