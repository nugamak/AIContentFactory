import { RunProgress } from "../../ingest/RunProgress";
import { OriginalTransfer } from "./OriginalTransfer";
import { CircleStop, Info, Play, Plus, Radio, SearchX, ShieldAlert, TriangleAlert } from "lucide-react";
import { runIsActive, useCancelRun, useRunDetail, useWorkers } from "../../api/hooks";
import type { DiscoveryOverview, DiscoveryRun, ResultItem, RunDetail, ScoreComponent } from "../../api/types";
import { ConfirmButton } from "../../components/ConfirmButton";
import { Badge, Button, Callout, Card, Chip, SkeletonRows, Tooltip } from "../../components/primitives";
import { EmptyState, ErrorState, Fill } from "../../components/states";
import { useToast } from "../../components/Toast";
import { useI18n } from "../../i18n";
import { useFmt } from "../../lib/format";
import { RunButton } from "./Profiles";
import { Cmd, LEVEL_TONE, RunStateBadge, clock, useDiscoveryText } from "./common";

/* ---------------- one source ---------------- */

function Signal({ c }: { c: ScoreComponent }) {
  const { t } = useI18n();
  const x = t.discovery;
  const text = useDiscoveryText();
  const value = c.status === "OK" && c.level ? x.level[c.level] : x.componentStatus[c.status === "OK" ? "NOT_COMPUTED" : c.status];
  const tone = c.status === "OK" && c.level ? LEVEL_TONE[c.level] : "neutral";
  return (
    <Tooltip content={[x.componentText[c.kind], ...c.reasons.map(text.reason)].join(" ")}>
      <Badge tone={tone} dot={false}>
        {x.component[c.kind]}: {value}
      </Badge>
    </Tooltip>
  );
}

function Count({ value, label }: { value: number | null; label: string }) {
  const { t } = useI18n();
  const fmt = useFmt();
  return (
    <span>
      <b>{value === null ? t.discovery.source.hidden : fmt.number(value)}</b> {label}
    </span>
  );
}

function SourceCard({ item, rank, retentionDays, slug }: { slug?: string; item: ResultItem; rank?: number; retentionDays: number }) {
  const { t, f } = useI18n();
  const fmt = useFmt();
  const x = t.discovery;
  const s = x.source;
  const text = useDiscoveryText();
  const src = item.source;
  const m = item.metrics;
  const ev = item.event;
  const title = src.title ?? s.untitled;
  const licence = src.rights.evidence?.license;
  const licenceName = licence === "youtube" || licence === "creativeCommon" ? s.licence[licence] : null;
  const live = src.live_broadcast_content === "live" || src.live_broadcast_content === "upcoming";
  const queries = ev.matched_queries.map((q) => `“${q}”`).join(", ");

  return (
    <article className="src" aria-label={title}>
      <a className="src__thumb" href={src.url} target="_blank" rel="noopener noreferrer" tabIndex={-1} aria-hidden>
        {src.thumbnail_url ? <img src={src.thumbnail_url} alt="" loading="lazy" referrerPolicy="no-referrer" width={320} height={180} /> : <span className="src__noimg" />}
        {src.duration_seconds ? <span className="src__duration">{clock(src.duration_seconds)}</span> : null}
      </a>
      <div className="src__body">
        <h3 className="src__title">
          {rank !== undefined && <span className="src__rank">{rank}</span>}
          <a href={src.url} target="_blank" rel="noopener noreferrer">
            {title}
          </a>
        </h3>
        {src.metadata_state === "AVAILABLE" ? (
          <>
            <div className="src__meta">
              {src.channel_title && <span>{src.channel_title}</span>}
              {src.published_at && (
                <span>{new Date(src.published_at).getTime() > Date.now() ? f(s.airs, { date: fmt.dateTime(src.published_at) }) : f(s.published, { ago: fmt.ago(src.published_at) })}</span>
              )}
              {live && <Badge tone="warn" dot={false}>{s.liveUpcoming}</Badge>}
            </div>
            {m ? (
              <div className="src__metrics" title={f(s.metricsTip, { time: fmt.dateTime(m.observed_at), until: fmt.dateTime(m.retain_until) })}>
                <Count value={m.views} label={s.views} />
                <Count value={m.likes} label={s.likes} />
                <Count value={m.comments} label={s.comments} />
                <Count value={m.channel_subscribers} label={s.subscribers} />
                <span className="faint">{f(s.metricsAt, { ago: fmt.ago(m.observed_at) })}</span>
              </div>
            ) : (
              <div className="src__metrics faint">{s.noMetrics}</div>
            )}
          </>
        ) : (
          <p className="faint" style={{ fontSize: "var(--fs-xs)" }}>
            {src.metadata_state === "PURGED" ? f(s.purgedText, { days: retentionDays }) : s.unavailableText}
          </p>
        )}
        <div className="row wrap" style={{ gap: 6 }}>
          <Tooltip content={s.rightsTip}>
            <Badge tone={src.rights.status === "UNKNOWN" ? "warn" : "ok"} title={src.rights.status}>
              <ShieldAlert size={12} aria-hidden /> {s.rights[src.rights.status]}
            </Badge>
          </Tooltip>
          {item.components.map((c) => (
            <Signal key={c.kind} c={c} />
          ))}
          {ev.status !== "KEPT" && ev.filter_reason && <span className="faint" style={{ fontSize: "var(--fs-xs)" }}>{text.filter(ev.filter_reason)}</span>}
        </div>
        {slug && <OriginalTransfer item={item} slug={slug} />}
        <details className="src__why">
          <summary>
            {s.whyFound} · {s.whyRanked}
          </summary>
          <dl className="kv">
            <dt>{s.whyFound}</dt>
            <dd>
              {f(s.foundBy, { queries, page: ev.page + 1, pos: ev.position + 1 })}
              {src.first_seen_at && <span className="faint"> · {f(s.firstSeen, { ago: fmt.ago(src.first_seen_at) })}</span>}
            </dd>
            {item.components.map((c) => (
              <WhyRow key={c.kind} c={c} />
            ))}
            {licenceName && (
              <>
                <dt>{s.licenceTitle}</dt>
                <dd>{f(s.licenceSaid, { licence: licenceName })}</dd>
              </>
            )}
          </dl>
        </details>
      </div>
    </article>
  );
}

function WhyRow({ c }: { c: ScoreComponent }) {
  const { t } = useI18n();
  const x = t.discovery;
  const text = useDiscoveryText();
  return (
    <>
      <dt>{x.component[c.kind]}</dt>
      <dd>
        <span className="faint">{x.componentText[c.kind]}</span>
        <ul className="src__reasons">
          {c.reasons.map((r, i) => (
            <li key={i}>{text.reason(r)}</li>
          ))}
        </ul>
      </dd>
    </>
  );
}

/* ---------------- one run ---------------- */

function RunSummary({ overview, run, onShowRun }: { overview: DiscoveryOverview; run: DiscoveryRun; onShowRun: (id: string) => void }) {
  const { t } = useI18n();
  const fmt = useFmt();
  const x = t.discovery;
  const text = useDiscoveryText();
  const toast = useToast();
  const cancel = useCancelRun(overview.account.slug);
  const workers = useWorkers(run.state === "QUEUED"); // only a queued run waits for one
  // Discovery runs on a network worker (resource class NET).
  const netWorker = workers.data?.live.some((w) => w.kind === "NET" && w.state !== "STOPPING");
  const profile = overview.profiles.find((p) => p.id === run.profile_id);
  const active = runIsActive(run);
  const c = run.counts;
  const n = (v: number | undefined) => (v === undefined ? "—" : fmt.number(v));

  return (
    <div className="stack-sm">
      <div className="row-between wrap">
        <div className="row wrap">
          <RunStateBadge state={run.state} />
          <span className="faint" style={{ fontSize: "var(--fs-xs)" }}>
            {x.trigger[run.trigger]} · {fmt.dateTime(run.created_at)}
          </span>
          {run.data_origin === "FIXTURE" && (
            <Tooltip content={x.status.fixtureTip}>
              <Badge tone="demo" dot={false}>{x.fixtureData}</Badge>
            </Tooltip>
          )}
        </div>
        <div className="btn-row">
          {active && (
            <ConfirmButton
              icon={<CircleStop />}
              prompt={x.cancelPrompt}
              confirmLabel={x.cancelRun}
              onConfirm={() =>
                cancel.mutate(run.id, {
                  onSuccess: () => toast("ok", x.runCancelled),
                  onError: (err) => toast("error", x.cancelFailed, text.error(err)),
                })
              }
            >
              {x.cancelRun}
            </ConfirmButton>
          )}
          {!active && profile && profile.status !== "ARCHIVED" && <RunButton overview={overview} profile={profile} onStarted={onShowRun} variant="default" />}
        </div>
      </div>

      {active && (
        <div className="callout" role="status">
          <span className="spinner" aria-hidden />
          <div>{x.runText[run.state as "QUEUED" | "RUNNING" | "WAITING_RETRY"]}</div>
        </div>
      )}
      {run.state === "QUEUED" && workers.data && !netWorker && (
        <Callout tone="warn" icon={<Info />}>
          <Fill text={x.noWorker} values={{ cmd: <Cmd>.\factory.cmd supervise</Cmd> }} />
        </Callout>
      )}
      {run.state === "WAITING_RETRY" && run.error && <p className="faint" style={{ fontSize: "var(--fs-xs)" }}>{text.code(run.error.code, run.error.message)}</p>}
      {run.state === "FAILED" && run.error && (
        <Callout tone="danger" icon={<TriangleAlert />}>
          {text.code(run.error.code, run.error.message)}
          {run.error.code === "NO_CREDENTIAL" && (
            <>
              {" "}
              <Cmd>.\factory.cmd youtube set-key</Cmd>
            </>
          )}
        </Callout>
      )}

      <dl className="kv run-facts">
        <dt>{x.facts.queries}</dt>
        <dd className="chip-list">
          {run.queries.map((q) => (
            <Chip key={q}>{q}</Chip>
          ))}
        </dd>
        <dt>{x.facts.searchCalls}</dt>
        <dd className="mono">
          {fmt.number(run.quota.search_calls)} <span className="faint">· {x.facts.units.toLowerCase()} {fmt.number(run.quota.units)}</span>
        </dd>
        <dt>{x.facts.found}</dt>
        <dd className="mono">
          {n(c.candidates)} <span className="faint">· {x.facts.kept.toLowerCase()} {n(c.kept)} · {x.facts.filtered.toLowerCase()} {n(c.filtered_out)} · {x.facts.unavailable.toLowerCase()} {n(c.unavailable)} · {x.facts.newSources.toLowerCase()} {n(c.new_sources)}</span>
        </dd>
        {run.finished_at && (
          <>
            <dt>{x.facts.finished}</dt>
            <dd>{fmt.dateTime(run.finished_at)}</dd>
          </>
        )}
        {run.ranking?.ai_state && (
          <>
            <dt>{t.enums.role[overview.ai.role]}</dt>
            <dd>
              {x.aiRun[run.ranking.ai_state]}
              {run.ranking.ai_reason && <span className="faint"> · {text.reason({ code: run.ranking.ai_reason, params: {} })}</span>}
            </dd>
          </>
        )}
      </dl>
      {run.warnings.length > 0 && (
        <Callout tone="warn" icon={<TriangleAlert />}>
          <span className="field__label" style={{ display: "block" }}>{x.warnings}</span>
          <ul className="src__reasons">
            {run.warnings.map((w, i) => (
              <li key={i}>{text.warning(w)}</li>
            ))}
          </ul>
        </Callout>
      )}
    </div>
  );
}

function RunResults({ detail, retentionDays, slug }: { slug: string; detail: RunDetail; retentionDays: number }) {
  const { t, f } = useI18n();
  const x = t.discovery;
  const { kept, filtered, unavailable } = detail.results;
  if (detail.run.data_origin === "LOCAL_IMPORT") {
    return <Card title={detail.run.provider === "YOUTUBE" ? "YouTube" : "Instagram"}>
      {detail.run.local_topic && <p>{t.ingest.topic} · {detail.run.local_topic}</p>}
      <p>{t.ingest.originalNote}</p>
      {detail.run.local_pipeline_id && <RunProgress key={detail.run.local_pipeline_id}
        slug={slug} runId={detail.run.local_pipeline_id}/>}
      {kept.map(({source}) => <a key={source.id} href={source.url} target="_blank" rel="noopener noreferrer">{source.url}</a>)}
    </Card>;
  }
  const done = detail.run.state === "COMPLETED" || detail.run.state === "FAILED" || detail.run.state === "CANCELLED";

  return (
    <>
      <Card title={x.results} icon={<Radio />} meta={f(x.resultsMeta, { n: kept.length })} flush>
        {kept.length === 0 ? (
          detail.run.state === "COMPLETED" ? (
            <EmptyState icon={<SearchX />} title={x.nothing} compact>
              {x.nothingText}
            </EmptyState>
          ) : done ? (
            <EmptyState icon={<SearchX />} title={x.noResults} compact>
              {x.noResultsText}
            </EmptyState>
          ) : (
            <div style={{ padding: "var(--s-4)" }}>
              <SkeletonRows rows={4} />
            </div>
          )
        ) : (
          <>
            <p className="faint src-note">{x.orderNote}</p>
            <div className="src-list">
              {kept.map((item, i) => (
                <SourceCard key={item.source.id} item={item} rank={i + 1} slug={slug} retentionDays={retentionDays} />
              ))}
            </div>
          </>
        )}
      </Card>
      {filtered.length > 0 && (
        <details className="card src-more">
          <summary className="card__head">
            <span className="card__title">{f(x.filteredTitle, { n: filtered.length })}</span>
          </summary>
          <div className="src-list">
            {filtered.map((item) => (
              <SourceCard key={item.source.id} item={item} retentionDays={retentionDays} />
            ))}
          </div>
        </details>
      )}
      {unavailable.length > 0 && (
        <details className="card src-more">
          <summary className="card__head">
            <span className="card__title">{f(x.unavailableTitle, { n: unavailable.length })}</span>
          </summary>
          <div className="src-list">
            {unavailable.map((item) => (
              <SourceCard key={item.source.id} item={item} retentionDays={retentionDays} />
            ))}
          </div>
        </details>
      )}
    </>
  );
}

/* ---------------- tab ---------------- */

export function Results({
  overview,
  runId,
  onShowRun,
  onCreateProfile,
}: {
  overview: DiscoveryOverview;
  runId: string | null;
  onShowRun: (id: string) => void;
  onCreateProfile: () => void;
}) {
  const { t, f } = useI18n();
  const fmt = useFmt();
  const x = t.discovery;
  const runs = overview.runs;
  const selected = runId ?? runs[0]?.id ?? null;
  const detail = useRunDetail(overview.account.slug, selected);
  const profileName = (item: DiscoveryRun) => item.data_origin === "LOCAL_IMPORT"
    ? (item.provider === "YOUTUBE" ? "YouTube" : "Instagram") :
    overview.profiles.find((p) => p.id === item.profile_id)?.name ?? "—";

  if (runs.length === 0 && !runId) {
    const ready = overview.profiles.filter((p) => p.status === "ACTIVE");
    return (
      <Card>
        {overview.profiles.length === 0 ? (
          <EmptyState title={x.noProfile} action={<Button variant="primary" icon={<Plus />} onClick={onCreateProfile}>{x.createProfile}</Button>}>
            {x.noProfileText}
          </EmptyState>
        ) : (
          <EmptyState icon={<Play />} title={x.noRun} action={<div className="btn-row">{ready.map((p) => <RunButton key={p.id} overview={overview} profile={p} onStarted={onShowRun} />)}</div>}>
            {x.noRunText}
          </EmptyState>
        )}
      </Card>
    );
  }

  // Keep the live run state from the overview when the detail is older (both poll).
  const run = detail.data?.run ?? runs.find((r) => r.id === selected) ?? null;

  return (
    <div className="stack">
      <Card title={run ? profileName(run) : x.runPick}>
        <div className="stack-sm">
          {runs.length > 1 && (
            <select className="select select--sm" aria-label={x.runPick} value={selected ?? ""} onChange={(e) => onShowRun(e.target.value)}>
              {runs.map((r) => (
                <option key={r.id} value={r.id}>
                  {f(x.runOption, { time: fmt.dateTime(r.created_at), profile: profileName(r), state: x.runState[r.state] })}
                </option>
              ))}
            </select>
          )}
          {run?.data_origin === "LOCAL_IMPORT" ? fmt.dateTime(run.created_at) : run ? <RunSummary overview={overview} run={run} onShowRun={onShowRun} /> : detail.isError ? <ErrorState error={detail.error} compact /> : <SkeletonRows rows={4} />}
        </div>
      </Card>
      {detail.isError && run ? (
        <ErrorState error={detail.error} onRetry={() => void detail.refetch()} compact />
      ) : detail.data ? (
        <RunResults slug={overview.account.slug} detail={detail.data} retentionDays={overview.youtube.retention_days} />
      ) : (
        <Card>
          <SkeletonRows rows={6} />
        </Card>
      )}
      {run?.data_origin !== "LOCAL_IMPORT" && <p className="faint row" style={{ fontSize: "var(--fs-xs)", alignItems: "flex-start" }}>
        <Info size={12} aria-hidden style={{ flex: "none", marginTop: 3 }} /> {f(x.provenance, { days: overview.youtube.retention_days })}
      </p>}
    </div>
  );
}
