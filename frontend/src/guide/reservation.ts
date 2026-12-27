import type { GpuLock, Telemetry } from "../api/types";

export function gpuGuard(f: { tel?: Telemetry; clock?: number; gpuReserved?: boolean }, now: number) {
  const g = f.tel?.gpu;
  return (
    !f.clock ||
    now - f.clock > 30000 ||
    g?.available !== true ||
    g.utilization_pct == null ||
    !Number.isFinite(g.utilization_pct) ||
    g.utilization_pct < 0 ||
    g.utilization_pct > 80 ||
    f.gpuReserved !== false
  );
}

type Snapshot = {
  gpu_lock_name: string;
  gpu_locks: Pick<GpuLock, "lock_name" | "state">[];
  gpu_reserved: boolean;
};

export function released(snapshot: Snapshot | undefined) {
  if (
    !snapshot || snapshot.gpu_reserved !== false ||
    typeof snapshot.gpu_lock_name !== "string" || !snapshot.gpu_lock_name ||
    !Array.isArray(snapshot.gpu_locks)
  ) return false;
  // A new installation creates the registry row on its first reservation.
  if (!snapshot.gpu_locks.length) return true;
  const matches = snapshot.gpu_locks.filter(row => row?.lock_name === snapshot.gpu_lock_name);
  return matches.length === 1 && matches[0]?.state === "AVAILABLE";
}

type Read = <T>(path: string, signal: AbortSignal) => Promise<T | undefined>;

// One request at a time, only while the live guide could actually render.
// This is an observation of the current installation, never a GPU admission check.
export function watchReservation(read: Read, allow: (free: boolean) => void) {
  let stopped = false;
  let timer: ReturnType<typeof setTimeout>;
  let current: AbortController | undefined;
  let validUntil = 0;
  let seenLock = false;
  let allowed = false;
  function publish(value: boolean) {
    if (!stopped && allowed !== value) {
      allowed = value;
      allow(value);
    }
  }

  async function poll() {
    const ctl = new AbortController();
    current = ctl;
    const timeout = setTimeout(() => {
      ctl.abort();
      validUntil = 0;
      publish(false);
    }, 1200);
    let next = 250;
    try {
      async function probe() {
        const data = await read<Snapshot>("workers?gpu_only=true", ctl.signal);
        // Once the registry exists its disappearance is not proof of release.
        if (data?.gpu_locks?.length) seenLock = true;
        if (seenLock && !data?.gpu_locks?.length) return;
        return data;
      }
      const snapshot = await probe();
      if (stopped || ctl.signal.aborted) return;
      if (!released(snapshot)) {
        validUntil = 0;
        publish(false);
        if (!snapshot) next = 1000;
        return;
      }
      if (performance.now() >= validUntil) {
        const tel = await read<Telemetry>("system/telemetry", ctl.signal);
        if (stopped || ctl.signal.aborted) return;
        const now = Date.now();
        if (gpuGuard({ tel, clock: now, gpuReserved: false }, now)) {
          publish(false);
          next = 2000;
          return;
        }
        // A new lease may have started while reading the GPU driver.
        if (!released(await probe()) || ctl.signal.aborted) {
          publish(false);
          return;
        }
        validUntil = performance.now() + 15000;
      }
      publish(true);
    } catch {
      validUntil = 0;
      publish(false);
      next = 1000;
    } finally {
      clearTimeout(timeout);
      if (!stopped) timer = setTimeout(poll, next);
    }
  }
  void poll();
  return () => {
    stopped = true;
    clearTimeout(timer);
    current?.abort();
  };
}
