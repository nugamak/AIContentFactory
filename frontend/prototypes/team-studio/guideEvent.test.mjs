import assert from "node:assert/strict";
import { test } from "node:test";
import { guideEvent } from "../../src/guide/guideEvent.ts";

const job = { id: "one", account_id: "a", attempts: 1, state: "RUNNING" };
const done = { ...job, state: "COMPLETED" };
test("the guide reacts only to an observed job in this account", () => {
  assert.equal(guideEvent("a", [], [job]), "running");
  assert.equal(guideEvent("a", [job], [done]), "done");
  assert.equal(guideEvent("a", [job], [{ ...done, state: "FAILED" }]), "error");
  assert.equal(guideEvent("b", [job], [job]), "idle");
  assert.equal(guideEvent("a", [done], [done]), "idle");
});
test("no terminal gesture on first load, stale attempts, ambiguous transitions or lost observations", () => {
  assert.equal(guideEvent("a", undefined, [done]), "idle");
  assert.equal(guideEvent("a", [job], undefined), "idle");
  assert.equal(guideEvent("a", [job, { ...job, id: "two" }], [done]), "idle");
  for (const change of [{ id: "two" }, { account_id: "b" }, { attempts: 2 }, { state: "CANCELLED" }])
    assert.equal(guideEvent("a", [job], [{ ...done, ...change }]), "idle");
});
