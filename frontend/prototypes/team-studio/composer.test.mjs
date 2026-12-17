import test from "node:test";
import assert from "node:assert/strict";
import { knownSpend, latestDuration, inspect, maxBytes, modelList, gpuGuard } from "./compose.ts";
import { propose } from "./assistant.ts";
import { template } from "./graph.ts";
const t = (ru, en) => en;
const png = new File([Uint8Array.of(137, 80, 78, 71, 13, 10, 26, 10)], "image.png", { type: "image/png" });
const pdf = new File(["%PDF-1.0"], "note.pdf", { type: "application/pdf" });
test("local viewer checks type and signature, file count and bytes", async () => {
  const { signal } = new AbortController();
  await inspect([png, pdf], 1, t, signal);
  await assert.rejects(inspect([png, pdf], 2, t, signal), /three/);
  await assert.rejects(
    inspect([new File(["<html>"], "fake.png", { type: "image/png" })], 0, t, signal),
    /match/,
  );
  await assert.rejects(
    inspect([new File(["<svg>"], "image.svg", { type: "image\/svg+xml" })], 0, t, signal),
    /Choose/,
  );
  await assert.rejects(inspect([{ size: maxBytes + 1, type: "image/png" }], 0, t, signal), /8 MB/);
});
test("cancellation during header read prevents adding the batch", async () => {
  const c = new AbortController();
  const pending = inspect([png, pdf], 0, t, c.signal);
  c.abort();
  await assert.rejects(pending, { name: "AbortError" });
});
test("unknown, stale, busy or cross-account GPU state prevents optional motion and local suggestions", () => {
  const f = { clock: 500, tel: { gpu: { available: true, utilization_pct: 10 } }, gpuReserved: false };
  assert.equal(gpuGuard(f, 900), false);
  for (const feed of [
    {},
    { ...f, gpuReserved: true },
    { ...f, gpuReserved: undefined },
    { ...f, clock: -30500 },
    { ...f, tel: { gpu: { available: true, utilization_pct: 81 } } },
    { ...f, tel: { gpu: { available: true } } },
  ])
    assert.equal(gpuGuard(feed, 900), true);
});
test("provider catalog only offers active available unpaid text candidates", () => {
  const one = {
    id: "one",
    label: "One",
    provider: "local",
    status: "active",
    capabilities: ["text"],
    paid: false,
  };
  const p = {
    roles: {
      providers: [
        { id: "local", paid: false, available: true },
        { id: "remote", paid: true, available: true },
      ],
      models: [
        one,
        { ...one, id: "2", paid: true },
        { ...one, id: "3", provider: "remote" },
        { ...one, id: "4", status: "retired" },
        { ...one, provider: "missing" },
        { ...one, capabilities: ["video"] },
      ],
    },
  };
  assert.deepEqual(modelList(undefined, false), []);
  assert.deepEqual(modelList({ roles: { models: [one] } }, false), []);
  assert.equal(
    modelList({ roles: { ...p.roles, models: [{ ...one, paid: undefined }] } }, false)[0].reason,
    "UNAVAILABLE",
  );
  assert.deepEqual(
    modelList(p, false).map((x) => x.reason),
    [null, "PAID", "PAID", "UNAVAILABLE", "NEEDS_SETUP"],
  );
  assert.equal(modelList(p, true)[0].reason, "GPU");
});
test("an absent cost record is never a zero and currencies stay separate", () => {
  assert.equal(knownSpend({}, "en"), undefined);
  assert.equal(knownSpend({ costs: { today: { spent: [] } } }, "en"), undefined);
  assert.equal(
    knownSpend(
      {
        costs: {
          today: {
            spent: [
              { amount_micros: 500000, currency: "USD" },
              { amount_micros: 0, currency: "EUR" },
            ],
            unknown_cost_calls: 1,
          },
        },
      },
      "en",
    ),
    "0.5 USD + 0 EUR + ?",
  );
});
test("duration is for the latest completed job only", () => {
  const one = {
    id: "1",
    state: "COMPLETED",
    started_at: "2026-12-01T10:00:00Z",
    finished_at: "2026-12-01T10:00:07Z",
  };
  assert.deepEqual(
    latestDuration({
      jobs: [one, { ...one, id: "2", state: "FAILED", finished_at: "2026-12-01T10:01:07Z" }],
    }),
    { id: "1", seconds: 7 },
  );
  assert.equal(latestDuration({ jobs: [{ ...one, started_at: "2026-12-01T11:00:00Z" }] }), undefined);
});
test("mode forwards a brief to the existing proposal, never skips the action guard", () => {
  const a = { id: "A", slug: "gaming", name: "Gaming", language: "ru" };
  const ask = (q) => propose(q, template("story", t), a, [a], t);
  for (const [mode, brief, recipe] of [
    ["AI Director", "A lantern", "story"],
    ["Workflow", "Product demo", "product"],
  ]) {
    const change = ask(mode + ": " + brief).proposal.change;
    assert.equal(change.recipe, recipe);
    assert.equal(change.brief, brief);
    assert.equal(ask(mode + ": Publish now").kind, "blocked");
  }
});
