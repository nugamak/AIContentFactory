import { Cpu, Lock, MonitorCog, Server, Terminal } from "lucide-react";
import { useTelemetry, useWorkers } from "../api/hooks";
import type { GpuLock } from "../api/types";
import { PageHeader } from "../components/PageHeader";
import { Badge, Callout, Card, SkeletonRows } from "../components/primitives";
import { ResourceGauge } from "../components/ResourceGauge";
import { QueryView } from "../components/states";
import { WorkerCard } from "../components/WorkerCard";
import { ago, dateTime, duration, mbToGb, shortId, type Tone } from "../lib/format";

const LOCK_TONE: Record<GpuLock["state"], Tone> = { AVAILABLE: "ok", LOCKED: "accent", RECOVERING: "warn", STALE: "danger" };
const LOCK_TEXT: Record<GpuLock["state"], string> = {
  AVAILABLE: "Free. The next GPU job can take it.",
  LOCKED: "Held by one job. Others wait (one heavy GPU job at a time).",
  RECOVERING: "Cooling down after release; free VRAM is checked before the next job.",
  STALE: "The owner stopped sending heartbeats. Recovery frees it.",
};

function GpuSection() {
  const workers = useWorkers();
  const telemetry = useTelemetry();
  const gpu = telemetry.data?.gpu;
  return (
    <Card title="GPU" icon={<MonitorCog />} meta={gpu?.available ? gpu.name : undefined}>
      <QueryView query={workers}>
        {(w) => {
          const lock = w.gpu_locks.find((l) => l.lock_name === w.gpu_lock_name);
          const state = lock?.state ?? "AVAILABLE";
          return (
            <div className="grid grid-2">
              <div className="stack">
                <div className="row-between">
                  <span className="row">
                    <Lock size={14} className="faint" />
                    <span className="mono">{w.gpu_lock_name}</span>
                  </span>
                  <Badge tone={LOCK_TONE[state]} pulse={state === "LOCKED"}>
                    {state}
                  </Badge>
                </div>
                <p className="muted" style={{ fontSize: "var(--fs-sm)" }}>{LOCK_TEXT[state]}</p>
                {lock && state !== "AVAILABLE" && (
                  <dl className="kv">
                    <dt>Job</dt>
                    <dd className="mono">{lock.job_id ? shortId(lock.job_id) : "—"}</dd>
                    <dt>Stage</dt>
                    <dd className="mono">{lock.stage ?? "—"}</dd>
                    <dt>PID</dt>
                    <dd className="mono">{lock.pid ?? "—"}</dd>
                    <dt>Est. VRAM</dt>
                    <dd className="mono">{lock.est_vram_mb ? `${mbToGb(lock.est_vram_mb)} GB` : "—"}</dd>
                    <dt>Heartbeat</dt>
                    <dd>{ago(lock.heartbeat_at)}</dd>
                  </dl>
                )}
                {!w.gpu_enabled && <Callout tone="warn">GPU work is disabled in settings.</Callout>}
              </div>
              <div className="stack">
                {gpu?.available ? (
                  <>
                    <ResourceGauge
                      label="VRAM in use"
                      percent={(gpu.used_mb / gpu.total_mb) * 100}
                      value={
                        <>
                          {mbToGb(gpu.used_mb)} <small>/ {mbToGb(gpu.total_mb)} GB</small>
                        </>
                      }
                      sub={`${mbToGb(gpu.free_mb)} GB free · includes other apps`}
                    />
                    <ResourceGauge
                      label="GPU load"
                      percent={gpu.utilization_pct}
                      value={gpu.utilization_pct === null ? "n/a" : `${gpu.utilization_pct}%`}
                      sub={`Driver ${gpu.driver}`}
                    />
                  </>
                ) : (
                  <ResourceGauge label="VRAM" percent={null} value={<span className="faint">unavailable</span>} sub={gpu && !gpu.available ? gpu.reason : "…"} />
                )}
                <p className="faint" style={{ fontSize: "var(--fs-xs)" }}>
                  A GPU worker starts only when a GPU job is ready and exits after that one job, which frees all its VRAM.
                </p>
              </div>
            </div>
          );
        }}
      </QueryView>
    </Card>
  );
}

export function Workers() {
  const workers = useWorkers();
  return (
    <>
      <PageHeader
        title="Workers"
        description="Worker processes started by the supervisor. Each runs inside its own Windows Job Object, so a stopped worker never leaves ffmpeg behind."
      />
      <div className="stack">
        <QueryView query={workers} loading={<Card><SkeletonRows rows={4} /></Card>}>
          {(w) => (
            <>
              {w.live.length === 0 && (
                <Callout icon={<Terminal />}>
                  <strong>The supervisor is not running.</strong> Start it in a terminal with{" "}
                  <code className="code">.\factory.cmd supervise</code>. Slots below show OFFLINE until then.
                </Callout>
              )}
              <div className="grid grid-auto-sm">
                {w.expected_slots.map((slot) => {
                  const kind = slot.replace(/\d+$/, "");
                  const index = Number(slot.slice(kind.length));
                  return <WorkerCard key={slot} slot={slot} worker={w.live.filter((x) => x.kind === kind)[index]} />;
                })}
                {w.live
                  .filter((x) => x.kind === "GPU")
                  .map((x) => (
                    <WorkerCard key={x.worker_uuid} slot="GPU0" worker={x} />
                  ))}
              </div>
            </>
          )}
        </QueryView>
        <GpuSection />
        <Card title="Recently stopped" icon={<Server />} flush>
          <QueryView
            query={workers}
            isEmpty={(w) => w.recent.length === 0}
            empty={<p className="faint" style={{ padding: 16, fontSize: "var(--fs-sm)" }}>No worker has stopped yet.</p>}
          >
            {(w) => (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Kind</th>
                      <th>PID</th>
                      <th>State</th>
                      <th className="col-num">Runtime</th>
                      <th className="col-num">Exit</th>
                      <th className="col-num">Stopped</th>
                    </tr>
                  </thead>
                  <tbody>
                    {w.recent.map((x) => (
                      <tr key={x.worker_uuid}>
                        <td className="row mono">
                          <Cpu size={13} className="faint" />
                          {x.kind}
                        </td>
                        <td className="mono">{x.pid}</td>
                        <td>
                          <Badge tone={x.state === "DEAD" ? "danger" : "neutral"}>{x.state === "DEAD" ? "Crashed" : "Stopped"}</Badge>
                        </td>
                        <td className="col-num">{duration(x.runtime_s)}</td>
                        <td className="col-num">{x.exit_code ?? "—"}</td>
                        <td className="col-num faint" title={dateTime(x.stopped_at)}>
                          {ago(x.stopped_at)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </QueryView>
        </Card>
      </div>
    </>
  );
}
