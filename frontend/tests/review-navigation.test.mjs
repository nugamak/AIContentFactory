import { test } from "node:test";
import assert from "node:assert/strict";
import { nextWordIndex } from "../src/review/navigation.ts";
test("large word windows clamp focus, support four arrows/Home/End and leave activation/Tab native", () => {
  assert.equal(nextWordIndex(10000, 333, "ArrowRight"), 334);
  assert.equal(nextWordIndex(10000, 333, "ArrowDown"), 334);
  assert.equal(nextWordIndex(10000, 333, "ArrowLeft"), 332);
  assert.equal(nextWordIndex(10000, 333, "ArrowUp"), 332);
  assert.equal(nextWordIndex(10000, 333, "Home"), 0);
  assert.equal(nextWordIndex(10000, 333, "End"), 9999);
  assert.equal(nextWordIndex(10000, 9999, "ArrowRight"), 9999);
  assert.equal(nextWordIndex(10000, 0, "ArrowLeft"), 0);
  for (const key of ["Tab", "Enter", " ", "Escape"]) assert.equal(nextWordIndex(10000, 333, key), null);
  assert.equal(nextWordIndex(0, 0, "Home"), null);
});
