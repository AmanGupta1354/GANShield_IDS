import { test } from "node:test";
import assert from "node:assert/strict";
import { mergeLogs, newestId } from "../logs.js";

const rows = (...ids) => ids.map((id) => ({ id }));

test("mergeLogs puts new rows first, dedupes and caps", () => {
  const merged = mergeLogs(rows(3, 2, 1), rows(5, 4, 3), 4);
  assert.deepEqual(merged.map((r) => r.id), [5, 4, 3, 2]);
});

test("mergeLogs returns the same list when nothing is new", () => {
  const current = rows(2, 1);
  assert.equal(mergeLogs(current, [], 10), current);
});

test("newestId finds the highest id, or 0 for an empty list", () => {
  assert.equal(newestId(rows(4, 9, 2)), 9);
  assert.equal(newestId([]), 0);
});
