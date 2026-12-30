import { Cpu, Lock, MonitorCog, Server } from "lucide-react";
import { Link } from "react-router-dom";
import { useTelemetry, useWorkers } from "../api/hooks";
import type { GpuLock } from "../api/types";
import { PageHeader } from "../components/PageHeader";
import { Badge, Callout, Card, SkeletonRows } from "../components/primitives";
import { ResourceGauge } from "../components/ResourceGauge";
import { Fill, QueryView } from "../components/states";
import { WorkerCard } from "../components/WorkerCard";
import { useI18n } from "../i18n";
import { mbToGb, shortId, type Tone, useFmt } from "../lib/format";

const LOCK_TONE: Record<GpuLock["state"], Tone> = { AVAILABLE: "ok", LOCKED: "accent", RECOVERING: "warn", STALE: "danger" };

function GpuSection() {
  const { t, f } = useI18n();
  const fmt = useFmt();
  const x = t.workers;
  const workers = useWorkers();
  const telemetry = useTelemetry();
  const gpu = telemetry.data?.gpu;
  const gb = t.common.gb;
  return (
    <Card title={x.gpu} icon={<MonitorCog />} meta={gpu?.available ? gpu.name : undefined}>
      <QueryView query={workers}>
        {(w) => {
          const lock = w.gpu_locks.find((l) => l.lock_name === w.gpu_lock_name);
          const state = lock?.state ?? "AVAILABLE";
          return (
            <div className="grid grid-2">
              <div className="stack">
                <div className="row-between">
                  <span className="row" style={{ minWidth: 0 }}>
                    <Lock size={14} className="faint" />
                    <span className="mono truncate" title={w.gpu_lock_name} translate="no">{w.gpu_lock_name}</span>
                  </span>
                  <Badge tone={LOCK_TONE[state]} pulse={state === "LOCKED"} title={state}>
                    {t.enums.lock[state]}
                  </Badge>
                </div>
                {(w.gpu_enabled || state !== "AVAILABLE") && (
                  <p className="muted" style={{ fontSize: "var(--fs-sm)" }}>{t.enums.lockText[state]}</p>
                )}
                {lock && state !== "AVAILABLE" && (
                  <dl className="kv">
                    <dt>{x.job}</dt>
                    <dd className="mono">{lock.job_id ? shortId(lock.job_id) : "—"}</dd>
                    <dt>{x.stage}</dt>
                    <dd className="mono" translate="no">{lock.stage ?? "—"}</dd>
                    <dt>{x.pid}</dt>
                    <dd className="mono">{lock.pid ?? "—"}</dd>
                    <dt>{x.estVram}</dt>
                    <dd className="mono">{lock.est_vram_mb ? `${mbToGb(lock.est_vram_mb)} ${gb}` : "—"}</dd>
                    <dt>{x.heartbeat}</dt>
                    <dd>{fmt.ago(lock.heartbeat_at)}</dd>
                  </dl>
                )}
                {!w.gpu_enabled && <Callout tone="warn">{x.gpuDisabled}</Callout>}
              </div>
              <div className="stack">
                {gpu?.available ? (
                  <>
                    <ResourceGauge
                      label={x.vramInUse}
                      percent={(gpu.used_mb / gpu.total_mb) * 100}
                      value={
                        <>
                          {mbToGb(gpu.used_mb)} <small>/ {mbToGb(gpu.total_mb)} {gb}</small>
                        </>
                      }
                      sub={f(x.vramFree, { gb: mbToGb(gpu.free_mb) })}
                    />
                    <ResourceGauge
                      label={x.gpuLoad}
                      percent={gpu.utilization_pct}
                      value={gpu.utilization_pct === null ? t.common.notAvailable : `${gpu.utilization_pct}%`}
                      sub={f(x.driver, { v: gpu.driver })}
                    />
                  </>
                ) : (
                  <ResourceGauge label="VRAM" percent={null} value={<span className="faint">{t.common.unavailable}</span>} sub={gpu && !gpu.available ? t.common.gpuUnavailable : "…"} />
                )}
                {w.gpu_enabled && <p className="faint" style={{ fontSize: "var(--fs-xs)" }}>{x.gpuNote}</p>}
              </div>
            </div>
          );
        }}
      </QueryView>
    </Card>
  );
}

export function Workers() {
  const { t } = useI18n();
  const fmt = useFmt();
  const x = t.workers;
  const workers = useWorkers();
  return (
    <>
      <PageHeader title={x.title} description={x.description} />
      <div className="stack">
        <QueryView query={workers} loading={<Card><SkeletonRows rows={4} /></Card>}>
          {(w) => (
            <>
              {w.live.length === 0 && (
                <Callout icon={<Server />}>
                  <div className="stack-sm">
                    <strong>{x.supervisorOff}</strong>
                    <p>{x.supervisorOffText} <Link className="link-button" to="/logs">{t.logs.title}</Link></p>
                    <details>
                      <summary>{x.sourceOnly}</summary>
                      <Fill text={x.sourceStart} values={{ cmd: <code className="code code--wrap" translate="no">.\factory.cmd supervise</code> }} />
                    </details>
                  </div>
                </Callout>
              )}
              <div className="grid grid-workers">
                {w.expected_slots.map((slot) => {
                  const kind = slot.replace(/\d+$/, "");
                  const index = Number(slot.slice(kind.length));
                  return <WorkerCard key={slot} slot={slot} worker={w.live.filter((y) => y.kind === kind)[index]} />;
                })}
                {w.live
                  .filter((y) => y.kind === "GPU")
                  .map((y) => (
                    <WorkerCard key={y.worker_uuid} slot="GPU0" worker={y} />
                  ))}
              </div>
            </>
          )}
        </QueryView>
        <GpuSection />
        <Card title={x.recentlyStopped} icon={<Server />} flush>
          <QueryView
            query={workers}
            isEmpty={(w) => w.recent.length === 0}
            empty={<p className="faint" style={{ padding: 16, fontSize: "var(--fs-sm)" }}>{x.noneStopped}</p>}
          >
            {(w) => (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>{x.colKind}</th>
                      <th>{x.pid}</th>
                      <th>{x.colState}</th>
                      <th className="col-num">{x.colRuntime}</th>
                      <th className="col-num">{x.colExit}</th>
                      <th className="col-num">{x.colStopped}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {w.recent.map((y) => (
                      <tr key={y.worker_uuid}>
                        <td className="row mono">
                          <Cpu size={13} className="faint" />
                          {y.kind}
                        </td>
                        <td className="mono">{y.pid}</td>
                        <td>
                          <Badge tone={y.state === "DEAD" ? "danger" : "neutral"} title={y.state}>
                            {y.state === "DEAD" ? x.crashed : x.stopped}
                          </Badge>
                        </td>
                        <td className="col-num">{fmt.duration(y.runtime_s)}</td>
                        <td className="col-num">{y.exit_code ?? "—"}</td>
                        <td className="col-num faint" title={fmt.dateTime(y.stopped_at)}>
                          {fmt.ago(y.stopped_at)}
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
