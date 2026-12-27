import assert from "node:assert/strict";
import test from "node:test";
import { setImmediate } from "node:timers/promises";
import { released, watchReservation } from "../../src/guide/reservation.ts";

const free = { gpu_lock_name: "studio", gpu_locks: [], gpu_reserved: false };
const lock = (state) => ({ ...free, gpu_locks: [{ lock_name: "studio", state }] });
const gpu = (utilization_pct) => ({ gpu: { available: true, utilization_pct } });
const path = "workers?gpu_only=true";

test("only an unreserved initial registry or our own available slot permits a telemetry check", () => {
  assert.ok(released(free));
  assert.ok(released(lock("AVAILABLE")));
  for (const data of [
    undefined, {}, { ...free, gpu_locks: null }, { ...free, gpu_reserved: undefined },
    { ...free, gpu_reserved: true }, { ...free, gpu_lock_name: "" },
    { ...lock("AVAILABLE"), gpu_lock_name: "other" },
    { ...lock("AVAILABLE"), gpu_reserved: true }, lock("STALE"), lock("LOCKED"), lock("RECOVERING"), lock("?"),
  ]) assert.equal(released(data), false);
});

test("a brief lease interrupts motion and recovery must be confirmed again after the driver read", async t => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const calls = [], events = [];
  let worker = free, utilization = 22;
  const stop = watchReservation(async key => {
    calls.push(key);
    if (key === path) return worker;
    if (utilization === 17) worker = lock("LOCKED");
    return gpu(utilization);
  }, v => events.push(v));
  async function step(ms = 250) { t.mock.timers.tick(ms); await setImmediate(); }
  await step(0);
  assert.deepEqual(calls, [path, "system/telemetry", path]);
  await step();
  assert.equal(calls.length, 4);
  worker = { ...free, gpu_reserved: true };
  await step();
  worker = lock("RECOVERING");
  await step();
  worker = free;
  await step();
  assert.deepEqual(events, [true, false]);
  worker = lock("AVAILABLE");
  utilization = 96;
  await step(1000);
  utilization = 17;
  await step(2000);
  assert.deepEqual(events, [true, false]);
  worker = lock("AVAILABLE");
  utilization = 9;
  await step();
  worker = undefined;
  await step();
  assert.deepEqual(events, [true, false, true, false]);
  stop();
  const total = calls.length;
  await step(3000);
  assert.equal(calls.length, total);
});

test("timeouts and teardown abort a single outstanding read and never restore from a late reply", async t => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const events = [];
  let pending, signal, stall = false, calls = 0;
  const stop = watchReservation(async (key, s) => {
    calls++;
    if (stall) {
      signal = s;
      return new Promise(resolve => { pending = resolve; });
    }
    return key === path ? free : gpu(10);
  }, v => events.push(v));
  await setImmediate();
  stall = true;
  t.mock.timers.tick(250);
  t.mock.timers.tick(1200);
  assert.equal(signal.aborted, true);
  assert.deepEqual(events, [true, false]);
  assert.equal(calls, 4);
  pending(free);
  await setImmediate();
  t.mock.timers.tick(250);
  stop();
  assert.equal(signal.aborted, true);
  pending(free);
  await setImmediate();
  t.mock.timers.tick(5000);
  assert.equal(calls, 5);
  assert.deepEqual(events, [true, false]);
});
