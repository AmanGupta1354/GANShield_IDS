import { test } from "node:test";
import assert from "node:assert/strict";
import { describeError } from "../errors.js";

test("falls back to the HTTP status when there is no detail", () => {
  assert.equal(describeError(undefined, 502), "Request failed (HTTP 502)");
});

test("passes HTTPException string details through", () => {
  assert.equal(describeError("Incorrect email or password", 401), "Incorrect email or password");
});

test("turns a FastAPI validation list into one readable sentence", () => {
  const detail = [
    { loc: ["body", "email"], msg: "value is not a valid email address: The domain is reserved." },
    { loc: ["body", "password"], msg: "String should have at least 6 characters" },
  ];
  assert.equal(
    describeError(detail, 422),
    "Email: The domain is reserved. Password: String should have at least 6 characters",
  );
});

test("omits the field name for body-level errors and missing messages", () => {
  assert.equal(describeError([{ loc: ["body"], msg: "Field required" }], 422), "Field required");
  assert.equal(describeError([{ loc: ["query", "limit"] }], 422), "Limit: is invalid");
});

test("stringifies unexpected detail shapes", () => {
  assert.equal(describeError({ code: 7 }, 500), '{"code":7}');
});
