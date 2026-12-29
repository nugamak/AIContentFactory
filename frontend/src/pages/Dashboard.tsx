import { useLayoutEffect, useRef } from "react";
import { HomeGuide, useHomeGuide } from "../guide/HomeGuide";
import { designPreview } from "../layout/QuickAccounts";
import { Activity, CalendarDays, CircleAlert, Clapperboard, Cpu, HardDrive, ListOrdered, MemoryStick, MonitorCog, Plug, Server, Users, Wallet } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import { ControlCenter } from "../layout/ControlCenter";
import { useAccounts, useConnections, useCosts, useJobs, useRecentErrors, useSystemStatus, useTelemetry, useWorkers } from "../api/hooks";
import type { SystemStatus, Telemetry } from "../api/types";
import { MetricCard } from "../components/MetricCard";
import { PageHeader } from "../components/PageHeader";
import { Badge, ButtonLink, Card, JobStateBadge, PlatformMark, Skeleton, SkeletonRows } from "../components/primitives";
import { ResourceGauge } from "../components/ResourceGauge";
import { EmptyState, ErrorState, QueryView } from "../components/states";
import { SLOT_TONE, slotState } from "../components/WorkerCard";
import { useI18n } from "../i18n";
import { accountPath, useCurrentAccount } from "../layout/AccountContext";
import { mbToGb, money, pct, shortId, type Tone, useFmt } from "../lib/format";

const SIGNAL: Record<SystemStatus["overall"], string> = {
  RUNNING: "var(--ok)",
  IDLE: "var(--neutral)",
  STOPPED: "var(--danger)",
  DEGRADED: "var(--warn)",
};

function useNowSentence() {
  const { t, f } = useI18n();
  return (s: SystemStatus) => {
    const d = t.dashboard;
    if (s.kill_switch.engaged) return d.nowStopped;
    if (!s.supervisor_running) return s.jobs.waiting ? f(d.nowWaitingNoWorkers, { n: s.jobs.waiting }) : d.nowNothing;
    if (s.jobs.active) return f(d.nowActive, { a: s.jobs.active, w: s.workers_live, q: s.jobs.waiting });
    return f(d.nowIdle, { w: s.workers_live });
  };
}

function Resources({ tel }: { tel: Telemetry | undefined }) {
  const { t, f } = useI18n();
  if (!tel) {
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
  const gpu = tel.gpu;
  const gb = t.common.gb;
  return (
    <div className="now__resources">
      <ResourceGauge label="CPU" icon={<Cpu />} percent={tel.cpu.percent} value={pct(tel.cpu.percent)} sub={f(t.common.threads, { n: tel.cpu.cores })} />
      <ResourceGauge
        label="RAM"
        icon={<MemoryStick />}
        percent={tel.ram.percent}
        value={
          <>
            {tel.ram.used_gb.toFixed(1)} <small>/ {tel.ram.total_gb.toFixed(1)} {gb}</small>
          </>
        }
        sub={f(t.common.used, { p: pct(tel.ram.percent) })}
      />
      <ResourceGauge
        label="VRAM"
        icon={<MonitorCog />}
        percent={gpu.available ? (gpu.used_mb / gpu.total_mb) * 100 : null}
        value={
          gpu.available ? (
            <>
              {mbToGb(gpu.used_mb)} <small>/ {mbToGb(gpu.total_mb)} {gb}</small>
            </>
          ) : (
            <span className="faint">{t.common.unavailable}</span>
          )
        }
        sub={gpu.available ? `${gpu.name}${gpu.utilization_pct !== null ? ` · GPU ${gpu.utilization_pct}%` : ""}` : t.common.gpuUnavailable}
      />
      <ResourceGauge
        label="DISK"
        icon={<HardDrive />}
        percent={((tel.disk.total_gb - tel.disk.free_gb) / tel.disk.total_gb) * 100}
        tone={tel.disk.state === "CRITICAL" ? "danger" : tel.disk.state === "WARNING" ? "warn" : "accent"}
        value={
          <>
            {Math.round(tel.disk.free_gb)} <small>{t.common.gbFree}</small>
          </>
        }
        sub={f(t.enums.disk[tel.disk.state], { gb: tel.disk.state === "CRITICAL" ? tel.disk.critical_gb : tel.disk.warning_gb })}
      />
    </div>
  );
}

function NowCard() {
  const { t, f } = useI18n();
  const fmt = useFmt();
  const sentence = useNowSentence();
  const status = useSystemStatus();
  const telemetry = useTelemetry();
  const s = status.data;
  const d = t.dashboard;
  return (
    <Card className="now" title={d.rightNow} icon={<Activity />} meta={s ? f(t.common.updated, { ago: fmt.ago(s.checked_at) }) : undefined}>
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
            <span className="now__signal" style={{ ["--tone" as string]: SIGNAL[s.overall] }} aria-hidden />
            <div className="grow">
              <p className="now__headline">{t.enums.headline[s.overall]}</p>
              <p className="now__sub">{sentence(s)}</p>
            </div>
            {!s.supervisor_running && !s.kill_switch.engaged && (
              <span className="code" title={d.runInTerminal} translate="no">
                factory supervise
              </span>
            )}
          </div>
        )}
        <Resources tel={telemetry.data} />
        <div className="now__queue">
          <div className="row-between" style={{ padding: "var(--s-3) var(--s-5) 0" }}>
            <span className="eyebrow">{d.queue}</span>
            <ButtonLink to="/queue" size="sm" variant="ghost">
              {d.openQueue}
            </ButtonLink>
          </div>
          <div className="metric-strip">
            <MetricCard label={d.running} value={s ? s.jobs.active : null} />
            <MetricCard label={d.waiting} value={s ? s.jobs.waiting : null} />
            <MetricCard label={d.failed} value={s ? s.jobs.failed : null} />
            <MetricCard label={d.deadLetter} value={s ? s.jobs.dead_letter : null} />
          </div>
        </div>
      </div>
    </Card>
  );
}

function RecentJobs({ jobs }: { jobs: ReturnType<typeof useJobs> }) {
  const { t } = useI18n();
  const fmt = useFmt();
  const d = t.dashboard;
  return (
    <Card title={d.recentJobs} icon={<ListOrdered />} flush actions={<ButtonLink to="/queue" size="sm" variant="ghost">{d.allJobs}</ButtonLink>}>
      <QueryView
        query={jobs}
        loading={<div style={{ padding: 16 }}><SkeletonRows rows={5} /></div>}
        isEmpty={(x) => x.jobs.length === 0}
        empty={
          <div style={{ padding: 16 }}>
            <EmptyState icon={<ListOrdered />} title={d.noJobs} compact>
              {d.noJobsText}
            </EmptyState>
          </div>
        }
      >
        {(x) => (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th className="hide-sm">{d.colJob}</th>
                  <th>{d.colStage}</th>
                  <th>{d.colState}</th>
                  <th className="col-num hide-sm">{d.colAttempt}</th>
                  <th className="col-num">{d.colUpdated}</th>
                </tr>
              </thead>
              <tbody>
                {x.jobs.map((job) => (
                  <tr key={job.id}>
                    <td className="mono faint hide-sm" translate="no">{shortId(job.id)}</td>
                    <td className="mono" translate="no">{job.stage}</td>
                    <td>
                      <JobStateBadge state={job.state} />
                    </td>
                    <td className="col-num hide-sm">
                      {job.attempts}/{job.max_attempts}
                    </td>
                    <td className="col-num faint">{fmt.ago(job.updated_at)}</td>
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
  const { t } = useI18n();
  const accounts = useAccounts();
  return (
    <Card title={t.dashboard.accounts} icon={<Users />} flush actions={<ButtonLink to="/accounts" size="sm" variant="ghost">{t.common.manage}</ButtonLink>}>
      <QueryView query={accounts} loading={<div style={{ padding: 16 }}><SkeletonRows rows={2} /></div>}>
        {(list) => (
          <div>
            {list.map((a) => (
              <Link key={a.slug} to={accountPath(a.slug)} className="list-row" style={{ display: "flex" }}>
                <span className="acct__avatar" style={{ width: 28, height: 28, fontSize: 13 }} aria-hidden>
                  {a.name.slice(0, 1)}
                </span>
                <div className="grow">
                  <div style={{ fontWeight: 600 }}>{a.name}</div>
                  <div className="faint truncate" style={{ fontSize: "var(--fs-xs)" }}>
                    {t.enums.mode[a.discovery.mode]}
                    {a.discovery.optional_topic ? ` · ${a.discovery.optional_topic}` : ""}
                  </div>
                </div>
                <div className="row hide-sm" style={{ gap: 4 }}>
                  {a.platforms.map((p) => (
                    <PlatformMark key={p} platform={p} />
                  ))}
                </div>
                <span className="mono" style={{ minWidth: 44, textAlign: "right" }}>
                  {a.produced_today}/{a.daily_target}
                </span>
                <Badge tone={a.status === "PAUSED" ? "warn" : "ok"}>{t.enums.accountStatus[a.status]}</Badge>
              </Link>
            ))}
          </div>
        )}
      </QueryView>
    </Card>
  );
}

function WorkersSummary() {
  const { t } = useI18n();
  const workers = useWorkers();
  return (
    <Card title={t.dashboard.workers} icon={<Server />} actions={<ButtonLink to="/workers" size="sm" variant="ghost">{t.common.details}</ButtonLink>}>
      <QueryView query={workers}>
        {(w) => {
          const lock = w.gpu_locks.find((l) => l.lock_name === w.gpu_lock_name);
          const lockState = lock?.state ?? "AVAILABLE";
          const lockTone: Tone = lockState === "AVAILABLE" ? "ok" : lockState === "LOCKED" ? "accent" : "warn";
          return (
            <div className="stack-sm">
              {w.expected_slots.map((slot) => {
                const kind = slot.replace(/\d+$/, "");
                const index = Number(slot.slice(kind.length));
                const st = slotState(w.live.filter((x) => x.kind === kind)[index]);
                return (
                  <div key={slot} className="row-between">
                    <span className="mono">{slot}</span>
                    <Badge tone={SLOT_TONE[st]} pulse={st === "BUSY"}>
                      {t.enums.slot[st]}
                    </Badge>
                  </div>
                );
              })}
              <div className="row-between" style={{ paddingTop: 8, borderTop: "1px solid var(--line)" }}>
                <span>{t.dashboard.gpuLock}</span>
                <Badge tone={lockTone} title={lockState}>
                  {t.enums.lock[lockState]}
                </Badge>
              </div>
            </div>
          );
        }}
      </QueryView>
    </Card>
  );
}

function ConnectionsSummary() {
  const { t } = useI18n();
  const connections = useConnections();
  return (
    <Card title={t.dashboard.connections} icon={<Plug />} actions={<ButtonLink to="/connections" size="sm" variant="ghost">{t.common.open}</ButtonLink>}>
      <QueryView query={connections}>
        {(items) => (
          <div className="stack-sm">
            {items.map((c) => (
              <div key={c.id} className="row-between">
                <PlatformMark platform={c.id} withLabel />
                <Badge tone={c.state === "CONNECTED" ? "ok" : "neutral"}>{t.enums.connState[c.state]}</Badge>
              </div>
            ))}
          </div>
        )}
      </QueryView>
    </Card>
  );
}

function CostsSummary() {
  const { t } = useI18n();
  const costs = useCosts();
  return (
    <Card title={t.dashboard.costsToday} icon={<Wallet />} actions={<ButtonLink to="/costs" size="sm" variant="ghost">{t.common.open}</ButtonLink>}>
      <QueryView query={costs}>
        {(c) => (
          <div className="stack-sm">
            <div className="row-between">
              <span className={`metric__value${c.today.spent === null ? " metric__value--muted" : ""}`} style={{ fontSize: 22 }}>
                {money(c.today.spent)}
              </span>
              {c.today.calls === 0 && <Badge tone="neutral">{t.dashboard.noPaidCalls}</Badge>}
            </div>
            <p className="faint" style={{ fontSize: "var(--fs-xs)" }}>
              {c.paid_calls_enabled ? t.costs.paidOn : t.costs.paidOff}
            </p>
          </div>
        )}
      </QueryView>
    </Card>
  );
}

function RecentErrors() {
  const { t } = useI18n();
  const fmt = useFmt();
  const errors = useRecentErrors();
  return (
    <Card title={t.dashboard.recentErrors} icon={<CircleAlert />} flush>
      <QueryView
        query={errors}
        loading={<div style={{ padding: 16 }}><SkeletonRows rows={2} /></div>}
        isEmpty={(e) => e.length === 0}
        empty={<p className="faint" style={{ padding: 16, fontSize: "var(--fs-sm)" }}>{t.dashboard.noErrors}</p>}
      >
        {(list) => (
          <div>
            {list.map((job) => (
              <div key={job.id} className="list-row" style={{ alignItems: "flex-start" }}>
                <div className="grow">
                  <div className="row wrap" style={{ marginBottom: 2 }}>
                    <span className="mono" style={{ fontSize: "var(--fs-xs)" }} translate="no">{job.stage}</span>
                    <JobStateBadge state={job.state} />
                  </div>
                  <div className="faint truncate mono" style={{ fontSize: "var(--fs-xs)" }} title={job.last_error ?? ""} translate="no">
                    {job.last_error}
                  </div>
                </div>
                <span className="faint mono" style={{ fontSize: "var(--fs-2xs)", whiteSpace: "nowrap" }}>
                  {fmt.ago(job.updated_at)}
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
  const [params] = useSearchParams();
  const { enabled, toggle } = useHomeGuide();
  const jobs = useJobs(8);
  const monitor = params.has("control") ? params.get("control") === "1" : designPreview;
  const { t, lang } = useI18n();
  const { accounts, accountsStatus, target } = useCurrentAccount();
  // A denied refresh can keep the previous list in the query cache.
  const productionAccount = accountsStatus === "success" ? accounts.find(account => account.slug === target) : undefined;
  const accountsLink = useRef<HTMLAnchorElement>(null);
  const shortcutFocused = useRef(false);
  useLayoutEffect(() => {
    if (accountsStatus === "error" && shortcutFocused.current && document.activeElement === document.body)
      accountsLink.current?.focus({ preventScroll: true });
    shortcutFocused.current = false;
  }, [accountsStatus]);
  const fmt = useFmt();
  const d = t.dashboard;
  return (
    <>
      <PageHeader eyebrow={fmt.today()} title={d.title} description={d.description}
        actions={<div className="btn-row">
          <ButtonLink to={monitor ? (designPreview ? "/?control=0" : "/") : "/?control=1"} icon={<Activity />}>
            {monitor ? (lang === "ru" ? "Закрыть диспетчерскую" : "Close Control Center") : (lang === "ru" ? "Диспетчерская" : "Control Center")}
          </ButtonLink>
          <a className="btn btn--ghost" href={`/landing?lang=${lang}`}>{d.productGuide}</a></div>} />
      {monitor && <ControlCenter />}
      <section className="studio-start" aria-labelledby="studio-start-title"
        onFocusCapture={event => { shortcutFocused.current = !!event.target.closest(".studio-start__account, .home-guide"); }}
        onBlurCapture={event => { if (event.relatedTarget) shortcutFocused.current = false; }}>
        <div>
          <h2 id="studio-start-title">{d.production}</h2>
          <p>{d.productionDesc}</p>
        </div>
        <div className="btn-row">
          <ButtonLink ref={accountsLink} to="/accounts" icon={<Users />} variant={productionAccount ? "default" : "primary"}>{t.nav.items.accounts}</ButtonLink>
          <ButtonLink to="/providers" icon={<Cpu />}>{t.nav.items.providers}</ButtonLink>
          {!monitor && <button type="button" className="btn guide-toggle" role="switch" aria-checked={enabled} onClick={toggle}>
            <span aria-hidden="true" />{d.guideToggle}
          </button>}
        </div>
        {accountsStatus === "error" && <p role="alert">{lang === "ru"
          ? "Не удалось проверить доступ к аккаунтам. Ссылки появятся после обновления списка."
          : "Could not verify account access. Shortcuts will return when the account list refreshes."}</p>}
        {enabled && !monitor && accountsStatus === "success" && <HomeGuide key={productionAccount?.id ?? "none"} account={productionAccount}
          jobs={jobs.data?.jobs} updated={jobs.dataUpdatedAt} />}
        {productionAccount && <div className="studio-start__account">
          <p>{lang === "ru" ? "Рабочий аккаунт" : "Production account"} <strong>{productionAccount.name}</strong></p>
          <div className="btn-row">
            <ButtonLink to={accountPath(productionAccount.slug, "workspace")}>{t.nav.items.workspace}</ButtonLink>
            <ButtonLink to={accountPath(productionAccount.slug, "daily")} icon={<CalendarDays />} variant="primary">{t.nav.items.daily}</ButtonLink>
            <ButtonLink to={accountPath(productionAccount.slug, "review")} icon={<Clapperboard />}>{t.nav.items.review}</ButtonLink>
          </div>
        </div>}
      </section>
      <div className="dash-hero"><NowCard /><WorkersSummary /></div>
      <div className="dash-grid">
        <div className="stack">
          {!designPreview && <AccountsSummary />}
          <RecentJobs jobs={jobs} />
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
