import {
  Activity,
  ChartColumn,
  CircleAlert,
  Cpu,
  HardDrive,
  ListOrdered,
  MemoryStick,
  MonitorCog,
  Plug,
  Server,
  Users,
  Wallet,
} from "lucide-react";
import { Link } from "react-router-dom";
import { useAccounts, useConnections, useCosts, useJobs, useRecentErrors, useSystemStatus, useTelemetry, useWorkers } from "../api/hooks";
import type { SystemStatus, Telemetry } from "../api/types";
import { MetricCard } from "../components/MetricCard";
import { PageHeader } from "../components/PageHeader";
import { Badge, ButtonLink, Card, JobStateBadge, PlatformMark, Skeleton, SkeletonRows } from "../components/primitives";
import { ResourceGauge } from "../components/ResourceGauge";
import { ComingSoon, EmptyState, ErrorState, QueryView } from "../components/states";
import { slotState } from "../components/WorkerCard";
import { MODE_LABEL, ago, mbToGb, pct, shortId, stateLabel, type Tone } from "../lib/format";

const HEADLINE: Record<SystemStatus["overall"], { tone: string; text: string }> = {
  RUNNING: { tone: "var(--ok)", text: "Factory is running" },
  IDLE: { tone: "var(--neutral)", text: "Factory is idle" },
  STOPPED: { tone: "var(--danger)", text: "Factory is stopped" },
  DEGRADED: { tone: "var(--warn)", text: "Factory is degraded" },
};

function nowSentence(s: SystemStatus): string {
  if (s.kill_switch.engaged) return "The emergency stop is on. No new job starts until you release it.";
  if (!s.supervisor_running) {
    return s.jobs.waiting
      ? `${s.jobs.waiting} job(s) are waiting, but no workers are online. Start the supervisor to process them.`
      : "No workers are online and nothing is waiting. Start the supervisor when you want jobs to run.";
  }
  if (s.jobs.active) return `${s.jobs.active} job(s) in progress on ${s.workers_live} worker(s); ${s.jobs.waiting} waiting.`;
  return `${s.workers_live} worker(s) online and waiting for work.`;
}

function Resources({ t }: { t: Telemetry | undefined }) {
  if (!t) {
    return (
      <div className="now__resources">
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className="stack-sm">
            <Skeleton width="50%" />
            <Skeleton height={6} />
          </div>
        ))}
      </div>
    );
  }
  const gpu = t.gpu;
  return (
    <div className="now__resources">
      <ResourceGauge label="CPU" icon={<Cpu />} percent={t.cpu.percent} value={pct(t.cpu.percent)} sub={`${t.cpu.cores} threads`} />
      <ResourceGauge
        label="RAM"
        icon={<MemoryStick />}
        percent={t.ram.percent}
        value={
          <>
            {t.ram.used_gb.toFixed(1)} <small>/ {t.ram.total_gb.toFixed(1)} GB</small>
          </>
        }
        sub={`${pct(t.ram.percent)} used`}
      />
      <ResourceGauge
        label="VRAM"
        icon={<MonitorCog />}
        percent={gpu.available ? (gpu.used_mb / gpu.total_mb) * 100 : null}
        value={
          gpu.available ? (
            <>
              {mbToGb(gpu.used_mb)} <small>/ {mbToGb(gpu.total_mb)} GB</small>
            </>
          ) : (
            <span className="faint">unavailable</span>
          )
        }
        sub={gpu.available ? `${gpu.name}${gpu.utilization_pct !== null ? ` · ${gpu.utilization_pct}% load` : ""}` : gpu.reason}
      />
      <ResourceGauge
        label="Disk"
        icon={<HardDrive />}
        percent={((t.disk.total_gb - t.disk.free_gb) / t.disk.total_gb) * 100}
        tone={t.disk.state === "CRITICAL" ? "danger" : t.disk.state === "WARNING" ? "warn" : "accent"}
        value={
          <>
            {Math.round(t.disk.free_gb)} <small>GB free</small>
          </>
        }
        sub={t.disk.state === "OK" ? "Data drive healthy" : `${t.disk.state.toLowerCase()} — below ${t.disk.warning_gb} GB`}
      />
    </div>
  );
}

function NowCard() {
  const status = useSystemStatus();
  const telemetry = useTelemetry();
  const s = status.data;
  return (
    <Card className="now" title="Right now" icon={<Activity />} meta={s ? `updated ${ago(s.checked_at)}` : undefined}>
      <div className="card__body--flush">
        {status.isError ? (
          <div style={{ padding: "var(--s-4)" }}>
            <ErrorState error={status.error} onRetry={() => void status.refetch()} compact />
          </div>
        ) : !s ? (
          <div className="now__state">
            <Skeleton width={40} height={40} radius={20} />
            <div className="stack-sm grow">
              <Skeleton width="40%" height={18} />
              <Skeleton width="70%" />
            </div>
          </div>
        ) : (
          <div className="now__state">
            <span className="now__signal" style={{ ["--tone" as string]: HEADLINE[s.overall].tone }} aria-hidden />
            <div className="grow">
              <p className="now__headline">{HEADLINE[s.overall].text}</p>
              <p className="now__sub">{nowSentence(s)}</p>
            </div>
            {!s.supervisor_running && !s.kill_switch.engaged && (
              <span className="code" title="Run this in a terminal on this machine">
                factory supervise
              </span>
            )}
          </div>
        )}
        <Resources t={telemetry.data} />
        <div className="now__queue">
          <div className="row-between" style={{ padding: "var(--s-3) var(--s-5) 0" }}>
            <span className="eyebrow">Queue</span>
            <ButtonLink to="/queue" size="sm" variant="ghost">
              Open queue
            </ButtonLink>
          </div>
          <div className="metric-strip">
            <MetricCard label="Running" value={s ? s.jobs.active : null} />
            <MetricCard label="Waiting" value={s ? s.jobs.waiting : null} />
            <MetricCard label="Failed" value={s ? s.jobs.failed : null} />
            <MetricCard label="Dead letter" value={s ? s.jobs.dead_letter : null} />
          </div>
        </div>
      </div>
    </Card>
  );
}

function TodayCard() {
  return (
    <Card title="Today's content" icon={<ChartColumn />} meta="from rendering on">
      <div className="card__body--flush metric-strip">
        <MetricCard label="Generated" value={null} hint="Phase 10" />
        <MetricCard label="Published" value={null} hint="Phase 12" />
        <MetricCard label="Failed" value={null} hint="Phase 10" />
        <MetricCard label="Review" value={null} hint="Phase 11" />
      </div>
    </Card>
  );
}

function RecentJobs() {
  const jobs = useJobs(8);
  return (
    <Card
      title="Recent jobs"
      icon={<ListOrdered />}
      flush
      actions={
        <ButtonLink to="/queue" size="sm" variant="ghost">
          All jobs
        </ButtonLink>
      }
    >
      <QueryView
        query={jobs}
        loading={<div style={{ padding: 16 }}><SkeletonRows rows={5} /></div>}
        isEmpty={(d) => d.jobs.length === 0}
        empty={
          <div style={{ padding: 16 }}>
            <EmptyState icon={<ListOrdered />} title="No jobs yet" compact>
              Jobs appear here as soon as discovery or a diagnostic run creates them. You can queue a self-test from
              the <Link to="/queue" style={{ color: "var(--accent-2)" }}>Queue</Link>.
            </EmptyState>
          </div>
        }
      >
        {(d) => (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th className="hide-sm">Job</th>
                  <th>Stage</th>
                  <th>State</th>
                  <th className="col-num hide-sm">Attempt</th>
                  <th className="col-num">Updated</th>
                </tr>
              </thead>
              <tbody>
                {d.jobs.map((job) => (
                  <tr key={job.id}>
                    <td className="mono faint hide-sm">{shortId(job.id)}</td>
                    <td className="mono">{job.stage}</td>
                    <td>
                      <JobStateBadge state={job.state} />
                    </td>
                    <td className="col-num hide-sm">
                      {job.attempts}/{job.max_attempts}
                    </td>
                    <td className="col-num faint">{ago(job.updated_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </QueryView>
    </Card>
  );
}

function AccountsSummary() {
  const accounts = useAccounts();
  return (
    <Card
      title="Accounts"
      icon={<Users />}
      flush
      actions={
        <ButtonLink to="/accounts" size="sm" variant="ghost">
          Manage
        </ButtonLink>
      }
    >
      <QueryView query={accounts} loading={<div style={{ padding: 16 }}><SkeletonRows rows={2} /></div>}>
        {(list) => (
          <div>
            {list.map((a) => (
              <Link key={a.slug} to={`/accounts/${a.slug}`} className="list-row" style={{ display: "flex" }}>
                <span className="acct__avatar" style={{ width: 28, height: 28, fontSize: 13 }} aria-hidden>
                  {a.name.slice(0, 1)}
                </span>
                <div className="grow">
                  <div style={{ fontWeight: 600 }}>{a.name}</div>
                  <div className="faint" style={{ fontSize: "var(--fs-xs)" }}>
                    {MODE_LABEL[a.discovery.mode]}
                    {a.discovery.optional_topic ? ` · ${a.discovery.optional_topic}` : ""}
                  </div>
                </div>
                <div className="row" style={{ gap: 4 }}>
                  {a.platforms.map((p) => (
                    <PlatformMark key={p} platform={p} />
                  ))}
                </div>
                <span className="mono" style={{ minWidth: 44, textAlign: "right" }}>
                  {a.produced_today}/{a.daily_target}
                </span>
                <Badge tone={a.status === "PAUSED" ? "warn" : "ok"}>{a.status === "PAUSED" ? "Paused" : "Ready"}</Badge>
              </Link>
            ))}
          </div>
        )}
      </QueryView>
    </Card>
  );
}

function WorkersSummary() {
  const workers = useWorkers();
  return (
    <Card
      title="Workers"
      icon={<Server />}
      actions={
        <ButtonLink to="/workers" size="sm" variant="ghost">
          Details
        </ButtonLink>
      }
    >
      <QueryView query={workers}>
        {(w) => {
          const lock = w.gpu_locks.find((l) => l.lock_name === w.gpu_lock_name);
          const lockTone: Tone = !lock || lock.state === "AVAILABLE" ? "ok" : lock.state === "LOCKED" ? "accent" : "warn";
          return (
            <div className="stack-sm">
              {w.expected_slots.map((slot) => {
                const kind = slot.replace(/\d+$/, "");
                const index = Number(slot.slice(kind.length));
                const worker = w.live.filter((x) => x.kind === kind)[index];
                const st = slotState(worker);
                const tone: Tone = st === "BUSY" ? "accent" : st === "IDLE" ? "ok" : st === "OFFLINE" ? "neutral" : "warn";
                return (
                  <div key={slot} className="row-between">
                    <span className="mono">{slot}</span>
                    <Badge tone={tone} pulse={st === "BUSY"}>
                      {st}
                    </Badge>
                  </div>
                );
              })}
              <div className="row-between" style={{ paddingTop: 8, borderTop: "1px solid var(--line)" }}>
                <span className="mono">GPU lock</span>
                <Badge tone={lockTone}>{lock?.state ?? "AVAILABLE"}</Badge>
              </div>
            </div>
          );
        }}
      </QueryView>
    </Card>
  );
}

function ConnectionsSummary() {
  const connections = useConnections();
  return (
    <Card
      title="Platform connections"
      icon={<Plug />}
      actions={
        <ButtonLink to="/connections" size="sm" variant="ghost">
          Open
        </ButtonLink>
      }
    >
      <QueryView query={connections}>
        {(items) => (
          <div className="stack-sm">
            {items
              .filter((c) => c.kind === "platform")
              .map((c) => (
                <div key={c.id} className="row-between">
                  <PlatformMark platform={c.id as "YOUTUBE"} withLabel />
                  <Badge tone={c.state === "CONNECTED" ? "ok" : "neutral"}>{stateLabel(c.state)}</Badge>
                </div>
              ))}
          </div>
        )}
      </QueryView>
    </Card>
  );
}

function CostsSummary() {
  const costs = useCosts();
  return (
    <Card title="Costs today" icon={<Wallet />} actions={<ButtonLink to="/costs" size="sm" variant="ghost">Open</ButtonLink>}>
      <QueryView query={costs}>
        {(c) => (
          <div className="stack-sm">
            <div className="row-between">
              <span className="metric__value metric__value--muted" style={{ fontSize: 22 }}>
                —
              </span>
              <Badge tone="neutral">No paid calls</Badge>
            </div>
            <p className="faint" style={{ fontSize: "var(--fs-xs)" }}>
              Every AI role runs on the free mock provider and all budgets are $0, so nothing can be spent. {c.reason}
            </p>
          </div>
        )}
      </QueryView>
    </Card>
  );
}

function RecentErrors() {
  const errors = useRecentErrors();
  return (
    <Card title="Recent errors" icon={<CircleAlert />} flush>
      <QueryView
        query={errors}
        loading={<div style={{ padding: 16 }}><SkeletonRows rows={2} /></div>}
        isEmpty={(e) => e.length === 0}
        empty={<p className="faint" style={{ padding: 16, fontSize: "var(--fs-sm)" }}>No failed jobs. Errors from the queue show up here.</p>}
      >
        {(list) => (
          <div>
            {list.map((job) => (
              <div key={job.id} className="list-row" style={{ alignItems: "flex-start" }}>
                <div className="grow">
                  <div className="row" style={{ marginBottom: 2 }}>
                    <span className="mono" style={{ fontSize: "var(--fs-xs)" }}>{job.stage}</span>
                    <JobStateBadge state={job.state} />
                  </div>
                  <div className="faint truncate" style={{ fontSize: "var(--fs-xs)" }} title={job.last_error ?? ""}>
                    {job.last_error}
                  </div>
                </div>
                <span className="faint mono" style={{ fontSize: "var(--fs-2xs)", whiteSpace: "nowrap" }}>
                  {ago(job.updated_at)}
                </span>
              </div>
            ))}
          </div>
        )}
      </QueryView>
    </Card>
  );
}

export function Dashboard() {
  return (
    <>
      <PageHeader
        eyebrow={new Date().toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" })}
        title="Dashboard"
        description="What the factory is doing, what it is waiting for, and what needs you."
      />
      <div className="dash-hero">
        <NowCard />
        <div className="stack">
          <TodayCard />
          <WorkersSummary />
        </div>
      </div>
      <div className="dash-grid">
        <div className="stack">
          <AccountsSummary />
          <RecentJobs />
          <Card title="Content performance" icon={<ChartColumn />}>
            <ComingSoon title="Views, retention and revenue per clip" phase="Phase 13" compact>
              Analytics are collected from the platforms after publishing starts. Nothing is estimated here.
            </ComingSoon>
          </Card>
        </div>
        <div className="stack">
          <RecentErrors />
          <ConnectionsSummary />
          <CostsSummary />
        </div>
      </div>
    </>
  );
}
