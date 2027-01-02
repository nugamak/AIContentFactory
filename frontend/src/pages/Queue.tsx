import { ChevronDown, ChevronRight, FlaskConical, ListFilter, ListOrdered, Pause, RotateCcw, X } from "lucide-react";
import { Fragment, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ApiError } from "../api/client";
import { listenForCancellation, notifyJobCancelled } from "../api/jobUpdates";
import { PreparedXJob } from "./PreparedXJob";
import { DailyJobResult, isDailyExport } from "./DailyJobResult";
import { useDiagnosticJob, useJobAction, useJobs } from "../api/hooks";
import type { Job, JobState, UploadObservation } from "../api/types";
import { ConfirmButton } from "../components/ConfirmButton";
import { JobStepper, type StepState, stepsFor } from "../components/JobStepper";
import { PageHeader } from "../components/PageHeader";
import { Popover } from "../components/Popover";
import { Button, Card, Chip, DemoBadge, Field, JobStateBadge, Segmented, SkeletonRows, Tooltip } from "../components/primitives";
import { EmptyState, QueryView } from "../components/states";
import { useToast } from "../components/Toast";
import { useI18n } from "../i18n";
import { useCurrentAccount } from "../layout/AccountContext";
import { shortId, useFmt } from "../lib/format";
import { SavedUpload } from "./SavedUpload";
import { PublicationVisibility } from "./PublicationVisibility";
import { META_STAGE, MUSE_STAGE, MuseAccountLinks, MuseJobResult } from "../workflow/MuseResult";
import { socialCopy } from "./socialCopy";

type FilterKey = "all" | "active" | "waiting" | "problems" | "done";
const FILTERS: Record<FilterKey, readonly JobState[] | null> = {
  all: null,
  active: ["LEASED", "RUNNING"],
  waiting: ["QUEUED", "RETRY_SCHEDULED", "WAITING_RESOURCE", "WAITING_APPROVAL", "WAITING_QUOTA"],
  problems: ["FAILED", "DEAD_LETTER", "PUBLISH_STATUS_UNKNOWN"],
  done: ["COMPLETED", "CANCELLED"],
};
const FILTER_KEYS = Object.keys(FILTERS) as FilterKey[];
const DEFAULT_PIPELINE = ["discover", "ingest", "transcribe", "analyze", "render", "publish"];

const CANCELLABLE: JobState[] = ["QUEUED", "LEASED", "RUNNING", "RETRY_SCHEDULED", "WAITING_RESOURCE", "WAITING_APPROVAL", "WAITING_QUOTA", "DEAD_LETTER"];
const RETRYABLE: JobState[] = ["FAILED", "DEAD_LETTER"];

function stepStateFor(state: JobState): StepState {
  if (state === "COMPLETED") return "done";
  if (state === "FAILED" || state === "DEAD_LETTER") return "failed";
  if (state === "RUNNING" || state === "LEASED") return "active";
  return "waiting";
}

/** Canonical stage IDs stay in data; only the label is translated. */
function useStageLabel() {
  const { t } = useI18n();
  return (key: string) => (t.enums.pipeline as Record<string, string>)[key] ?? key;
}

function queueActionHint(error: unknown, lang: string, fallback: string) {
  if (error instanceof ApiError && [401, 403].includes(error.status))
    return lang === "ru" ? "Проверьте права доступа." : "Check your access.";
  return fallback;
}

function SelfTest() {
  const { t, f, lang } = useI18n();
  const x = t.queue;
  const diag = useDiagnosticJob();
  const toast = useToast();
  const [stage, setStage] = useState<"noop" | "sleep" | "fail" | "gpu_hold">("sleep");
  const [seconds, setSeconds] = useState(10);
  return (
    <Popover
      label={x.selfTestLabel}
      align="end"
      triggerClassName="btn"
      trigger={
        <>
          <FlaskConical /> {x.selfTest}
        </>
      }
    >
      {(close) => (
        <div className="stop-panel">
          <div className="stop-panel__title">{x.selfTestTitle}</div>
          <p className="faint">{x.selfTestText}</p>
          <Field label={x.kind}>
            <Segmented
              name="diag"
              label={x.kindLabel}
              value={stage}
              onChange={setStage}
              options={(["sleep", "noop", "fail", "gpu_hold"] as const).map((k) => ({ value: k, label: x.kinds[k] }))}
            />
          </Field>
          {(stage === "sleep" || stage === "gpu_hold") && (
            <Field label={x.seconds}>
              <Segmented name="secs" label={x.seconds} value={seconds} onChange={setSeconds} options={[5, 10, 30, 60].map((s) => ({ value: s, label: f(t.time.s, { n: s }) }))} />
            </Field>
          )}
          <div className="btn-row" style={{ justifyContent: "flex-end" }}>
            <Button size="sm" variant="ghost" onClick={close}>
              {t.common.cancel}
            </Button>
            <Button
              size="sm"
              variant="primary"
              disabled={diag.isPending}
              onKeyDown={e => { if (e.key === "Enter" && e.repeat) e.preventDefault(); }}
              onClick={() =>
                diag.mutate(
                  { stage, seconds },
                  {
                    onSuccess: (r) => {
                      toast("ok", x.queued, f(x.queuedDetail, { id: shortId(r.job_id) }));
                      close();
                    },
                    onError: (e) => {
                      toast("error", lang === "ru" ? "Нет подтверждения самопроверки" : "Self-test not confirmed",
                        queueActionHint(e, lang, lang === "ru"
                          ? "Проверьте общую очередь без фильтров. Повторный запуск создаст новую задачу."
                          : "Check the queue with all filters cleared. Running again creates a new job."));
                      close();
                    },
                  },
                )
              }
            >
              {x.queueJob}
            </Button>
          </div>
        </div>
      )}
    </Popover>
  );
}

function isYouTubeVideoId(value: unknown): value is string {
  return typeof value === "string" && /^[A-Za-z0-9_-]{11}$/.test(value);
}

function queueObservation(job: Job): UploadObservation | null {
  if (job.stage !== "s3.youtube.upload" || job.resource_class !== "PUB" || job.state !== "PUBLISH_STATUS_UNKNOWN") return null;
  const observation = job.upload_observation;
  if (observation == null) return null;
  if (observation.outcome === "VIDEO_CONFIRMED" && isYouTubeVideoId(observation.video_id)) return observation;
  if (observation.outcome === "NO_EVIDENCE") return observation;
  return { outcome: "INDETERMINATE" };
}

function JobDetails({ job, accountSlug, observation }: { job: Job; accountSlug?: string; observation: UploadObservation | null }) {
  const { t, lang } = useI18n();
  const social = socialCopy[lang];
  const fmt = useFmt();
  const x = t.queue;
  const upload = job.stage === "s3.youtube.upload" && job.resource_class === "PUB";
  const xPost = job.stage === "s3.x.publish" && job.resource_class === "PUB";
  const socialMock = job.stage === "s3.social.mock" && job.resource_class === "PUB";
  const result = job.result;
  const acceptedVideo = upload && job.state === "COMPLETED" && result?.state === "UPLOAD_ACCEPTED"
    && typeof result.publication_id === "string" && /^[0-9A-HJKMNP-TV-Z]{26}$/.test(result.publication_id)
    && isYouTubeVideoId(result.video_id) ? result.video_id : null;
  const postId = xPost && job.state === "COMPLETED" && result?.phase === "POST_CONFIRMED"
    && typeof result.post_id === "string" && /^[1-9][0-9]{0,18}$/.test(result.post_id) ? result.post_id : null;
  const muse = job.stage === MUSE_STAGE || job.stage === META_STAGE;
  const dailyExport = isDailyExport(job.stage);
  const showUploadOutcome = xPost || socialMock || (upload && (job.state === "PUBLISH_STATUS_UNKNOWN" || job.state === "COMPLETED"));
  const mediaUnknown = job.state === "PUBLISH_STATUS_UNKNOWN" && typeof result?.inflight === "string"
    && ["INITIALIZE", "APPEND", "FINALIZE"].includes(result.inflight);
  return (
    <div className="grid grid-2 queue-job-details" style={{ padding: "var(--s-4)", background: "var(--surface-0)" }}>
      <dl className="kv">
        <dt>{x.jobId}</dt>
        <dd className="mono" translate="no">{job.id}</dd>
        <dt>{x.resource}</dt>
        <dd className="mono">{job.resource_class}</dd>
        <dt>{x.created}</dt>
        <dd>{fmt.dateTime(job.created_at)}</dd>
        <dt>{x.started}</dt>
        <dd>{fmt.dateTime(job.started_at)}</dd>
        <dt>{x.finished}</dt>
        <dd>{fmt.dateTime(job.finished_at)}</dd>
        <dt>{x.nextAttempt}</dt>
        <dd>{job.state === "RETRY_SCHEDULED" || job.state === "WAITING_RESOURCE" ? fmt.dateTime(job.next_attempt_at) : "—"}</dd>
        <dt>{x.worker}</dt>
        <dd className="mono">{job.lease_owner ? shortId(job.lease_owner) : "—"}</dd>
      </dl>
      <div className="stack-sm">
        {socialMock && <div>
          <strong>{social.local}</strong>
          <p>{job.state === "PUBLISH_STATUS_UNKNOWN" ? social.reason :
            job.state === "COMPLETED" && result?.mode === "MOCK" && result.phase === "COMPLETED"
              && typeof result.post_id === "string" && /^mock:(X|YOUTUBE|INSTAGRAM|TIKTOK|THREADS|BLUESKY):\S+$/.test(result.post_id)
              ? <>{social.receipt} <code>{result.post_id}</code></> : social.receiptMissing}</p>
          {accountSlug && <Link to={"/a/" + encodeURIComponent(accountSlug) + "/social"}>{social.open}</Link>}
        </div>}
        {xPost && <div role="status" aria-atomic="true">
          {postId ? <p>{x.xPostConfirmed} <a href={"https://x.com/i/web/status/" + postId} target="_blank"
            rel="noopener noreferrer"><code translate="no">{postId}</code></a></p>
            : <p>{mediaUnknown ? x.xMediaUnknown
              : job.state === "PUBLISH_STATUS_UNKNOWN" || job.state === "COMPLETED" ? x.xPostUnknown : x.xPostNoReceipt}</p>}
        </div>}
        {xPost && job.state === "QUEUED" && accountSlug && job.pipeline_id &&
          typeof result?.prepared_item_id === "string" && /^[0-9A-HJKMNP-TV-Z]{26}$/.test(result.prepared_item_id) &&
          <PreparedXJob key={[accountSlug,job.id,job.pipeline_id,result.prepared_item_id].join(":")}
            slug={accountSlug} job={job.id} item={result.prepared_item_id} run={job.pipeline_id}/>}
        {upload && (
          <div role="status" aria-atomic="true">
            {job.state === "PUBLISH_STATUS_UNKNOWN" && <>
              <p>{observation ? x.uploadObservation.detail[observation.outcome] : x.uploadObservation.missing}</p>
              {observation?.outcome === "VIDEO_CONFIRMED" && <p>{x.youtubeVideoId} <code translate="no">{observation.video_id}</code></p>}
              <p>{x.uploadObservation.blocked}</p>
            </>}
            {job.state === "COMPLETED" && <p>{acceptedVideo ? x.uploadAccepted : x.uploadUnconfirmed}</p>}
            {acceptedVideo && <p>{x.youtubeVideoId} <code translate="no">{acceptedVideo}</code></p>}
          </div>
        )}
        {upload && job.state === "PUBLISH_STATUS_UNKNOWN" && accountSlug &&
          <SavedUpload key={accountSlug + "/" + job.id} account={accountSlug} job={job.id}/>}
        {acceptedVideo && (
          <a href={`https://studio.youtube.com/video/${acceptedVideo}/edit`} target="_blank" rel="noopener noreferrer">
            {x.openVideoInStudio}
          </a>
        )}
        {acceptedVideo && accountSlug && typeof result?.publication_id === "string" && (
          <PublicationVisibility key={`${accountSlug}/${result.publication_id}/${acceptedVideo}`}
            account={accountSlug} publication={result.publication_id} video={acceptedVideo} />
        )}
        {muse && accountSlug && <MuseJobResult job={job} slug={accountSlug} />}
        {!muse && !showUploadOutcome && job.last_error && (
          <div>
            <span className="eyebrow">
              {x.lastError} {job.error_class && `· ${job.error_class}`}
            </span>
            <pre className="mono" style={{ margin: "6px 0 0", whiteSpace: "pre-wrap", fontSize: "var(--fs-xs)", color: "#ffb4b6" }} translate="no">
              {job.last_error}
            </pre>
          </div>
        )}
        {dailyExport && job.state === "COMPLETED" && <DailyJobResult job={job} slug={accountSlug}/>}
        {!dailyExport && !muse && !showUploadOutcome && job.result && (
          <div>
            <span className="eyebrow">{x.result}</span>
            <pre className="mono" style={{ margin: "6px 0 0", whiteSpace: "pre-wrap", fontSize: "var(--fs-xs)", color: "var(--text-2)" }} translate="no">
              {JSON.stringify(job.result, null, 2)}
            </pre>
          </div>
        )}
        {!dailyExport && !muse && !showUploadOutcome && !job.last_error && !job.result && <span className="faint">{x.noResult}</span>}
      </div>
    </div>
  );
}

function JobRow({ job, refreshQueue, toast, cancelError, pipeline, accountName, accountSlug, expanded, onToggle }:
  { job: Job; refreshQueue: () => Promise<unknown>; toast: ReturnType<typeof useToast>; cancelError: (job: Job) => void; pipeline: string[];
    accountName: string; accountSlug?: string; expanded: boolean; onToggle: () => void }) {
  const { t, f, lang } = useI18n();
  const fmt = useFmt();
  const stageLabel = useStageLabel();
  const x = t.queue;
  const observation = queueObservation(job);
  const action = useJobAction(job.id);
  const [checking, setChecking] = useState(false);
  useEffect(() => {
    if (!job.account_id || !CANCELLABLE.includes(job.state)) return;
    setChecking(false);
    let active = true;
    const stop = listenForCancellation(job.account_id, job.id, () => setChecking(true), () => {
      // Unmount an armed confirmation immediately. There is data for this
      // row, so refetch cancels an older in-flight list request.
      void refreshQueue().finally(() => { if (active) setChecking(false); });
    });
    return () => { active = false; stop(); };
  }, [job.account_id, job.id, job.state, refreshQueue]);
  // A row can disappear before its POST finishes (e.g. back to the full queue).
  const run = async (kind: "cancel" | "retry") => {
    try {
      const response = await action.mutateAsync(kind);
      if (kind === "retry") return toast("ok", x.requeued, shortId(job.id));
      if (response && "cancelled" in response && response.cancelled && response.job === "CANCELLED") {
        notifyJobCancelled(job.account_id, job.id);
        return toast("ok", x.cancelled, shortId(job.id));
      }
      const uncertain = response && "job" in response && response.job === "PUBLISH_STATUS_UNKNOWN";
      toast("info", x.notCancelled, uncertain ? x.uploadUnknown : shortId(job.id));
    } catch (e) {
      if (kind === "cancel") return cancelError(job);
      toast("error", x.notRetried, queueActionHint(e, lang, x.cancelCheck));
    }
  };
  return (
    <Fragment>
      <tr>
        <td style={{ width: 32, paddingRight: 0 }}>
          <Button size="sm" variant="ghost" iconOnly icon={expanded ? <ChevronDown /> : <ChevronRight />} onClick={onToggle} aria-expanded={expanded}>
            {f(x.detailsFor, { id: job.id })}
          </Button>
        </td>
        <td>
          <div className="mono" style={{ fontSize: "var(--fs-sm)" }} translate="no">{job.stage}</div>
          <div className="row" style={{ gap: 6 }}>
            <span className="faint mono" style={{ fontSize: "var(--fs-2xs)" }} translate="no">
              {shortId(job.id)} · {job.resource_class}
            </span>
            <Chip>{accountName}</Chip>
          </div>
          {observation && <div className="faint" style={{ fontSize: "var(--fs-xs)" }}>{x.uploadObservation.summary[observation.outcome]}</div>}
        </td>
        <td>
          {job.pipeline_step ? (
            <JobStepper compact label={job.stage} steps={stepsFor(pipeline, job.pipeline_step, stepStateFor(job.state), stageLabel)} />
          ) : (
            <Chip>{job.stage === MUSE_STAGE ? (lang === "ru" ? "Видео · MOCK" : "Video · MOCK")
              : job.stage === META_STAGE || isDailyExport(job.stage) ? stageLabel(job.stage) : x.diagnostic}</Chip>
          )}
        </td>
        <td>
          <JobStateBadge state={job.state} />
        </td>
        <td className="col-num" data-caption={x.colAttempt}>
          {job.attempts}/{job.max_attempts}
        </td>
        <td className="col-num faint" data-caption={x.colUpdated}>{fmt.ago(job.updated_at)}</td>
        <td>
          <div className="btn-row" style={{ justifyContent: "flex-end", flexWrap: "nowrap" }}>
            {!["s3.x.publish", "s3.social.mock", MUSE_STAGE, META_STAGE].includes(job.stage) && RETRYABLE.includes(job.state) && (
              <Button size="sm" icon={<RotateCcw />} onClick={() => run("retry")} disabled={action.isPending}
                onKeyDown={e => { if (e.key === "Enter" && e.repeat) e.preventDefault(); }}>
                {x.retry}
              </Button>
            )}
            <Tooltip content={x.pauseTip} align="end">
              <Button size="sm" variant="ghost" iconOnly icon={<Pause />} disabled>
                {x.pause}
              </Button>
            </Tooltip>
            {!checking && !["s3.x.publish", "s3.social.mock"].includes(job.stage) && CANCELLABLE.includes(job.state) && (
              <ConfirmButton icon={<X />} prompt={x.cancelPrompt} confirmLabel={x.cancelJob} variant="ghost" disabled={action.isPending} onConfirm={() => run("cancel")}>
                {x.cancel}
              </ConfirmButton>
            )}
          </div>
        </td>
      </tr>
      {expanded && (
        <tr>
          <td colSpan={7} style={{ padding: 0 }}>
            <JobDetails job={job} accountSlug={accountSlug} observation={observation} />
          </td>
        </tr>
      )}
    </Fragment>
  );
}

export function Queue() {
  const { t, f, lang } = useI18n();
  const x = t.queue;
  const stageLabel = useStageLabel();
  const { accounts, accountsStatus } = useCurrentAccount();
  // A failed refresh can leave data in the cache. A successful jobs read cannot verify it.
  const confirmed = useMemo(() => accountsStatus === "success" ? accounts : [], [accounts, accountsStatus]);
  const byId = useMemo(() => new Map(confirmed.map(a => [a.id, a])), [confirmed]);
  const [params, setParams] = useSearchParams();
  const requested = params.get("filter") as FilterKey | null;
  const requestedJob = params.get("job") || null;
  const filter: FilterKey = !requestedJob && requested && requested in FILTERS ? requested : "all";
  // The Queue covers the whole factory and filters inside the page (spec §7). The URL's
  // account goes to the backend as is, so an unknown one is an error, never "all jobs".
  const accountFilter = params.get("account") || null;
  const missing = accountFilter !== null && !confirmed.some(a => a.slug === accountFilter);
  const blocked = accountsStatus !== "success" || missing;
  // Only restore keyboard focus if the disappearing control or job still owned it.
  const restore = useRef(false);
  const filterRef = useCallback((node: HTMLLabelElement | null) => {
    if (!node) return;
    if (restore.current && document.activeElement === document.body)
      (node.querySelector<HTMLSelectElement>("select:enabled") ?? node).focus({ preventScroll: true });
    restore.current = false;
    return () => { if (node.contains(document.activeElement)) restore.current = true; };
  }, []);
  const listRef = useCallback((node: HTMLDivElement | null) => {
    if (!node) return;
    return () => { if (node.contains(document.activeElement)) restore.current = true; };
  }, []);
  const jobs = useJobs(200, accountFilter, requestedJob);
  const notify = useToast();
  // Keep the outcome across row remounts, but never send it into another account or page.
  const scope = useRef<string | null | undefined>(accountFilter);
  useLayoutEffect(() => {
    scope.current = blocked ? undefined : accountFilter;
    return () => { scope.current = undefined; };
  }, [accountFilter, blocked]);
  const toast: ReturnType<typeof useToast> = (...args) => {
    if (scope.current === accountFilter) notify(...args);
  };
  // useJobAction invalidates pre-cancel snapshots. If a new list mounted during
  // the POST, let its read settle before reporting the outcome for this exact row.
  const all = useMemo(() => jobs.data?.jobs.filter(job => {
    if (requestedJob && job.id !== requestedJob) return false;
    if (job.account_id === null) return accountFilter === null;
    const account = byId.get(job.account_id);
    return account && (!accountFilter || account.slug === accountFilter);
  }) ?? [], [jobs.data, accountFilter, requestedJob, byId]);
  const [unconfirmed, setUnconfirmed] = useState<{ filter: string | null; id: string; accountId: string | null }[]>([]);
  const cancelError = ({ id, account_id: accountId }: Job) => {
    if (scope.current === accountFilter) setUnconfirmed(rows => [...rows, { filter: accountFilter, id, accountId }]);
  };
  useEffect(() => {
    if (!unconfirmed.length || jobs.isFetching && !blocked) return;
    for (const { filter, id, accountId } of unconfirmed) {
      if (blocked || filter !== accountFilter || (requestedJob && requestedJob !== id)) continue;
      if (accountId !== null && !byId.has(accountId)) continue;
      const row = jobs.isSuccess && !jobs.isPaused
        ? all.find(j => j.id === id && j.account_id === accountId) : undefined;
      if (row?.state === "CANCELLED") {
        notifyJobCancelled(accountId, id);
        notify("ok", x.cancelled, shortId(id));
      } else notify("error", x.cancelUnconfirmed, row?.state === "PUBLISH_STATUS_UNKNOWN" ? x.uploadUnknown : x.cancelCheck);
    }
    setUnconfirmed([]);
  }, [unconfirmed, jobs.isFetching, jobs.isSuccess, jobs.isPaused, all, blocked, accountFilter, requestedJob, byId, notify, x]);
  const setParam = (key: "filter" | "account" | "job", value: string) => {
    const next = new URLSearchParams(params);
    if (key === "account") next.delete("job");
    if (key === "account" || key === "job") next.delete("museDoc");
    if (value) next.set(key, value);
    else next.delete(key);
    setParams(next, { replace: true });
  };
  const setFilter = (key: FilterKey) => setParam("filter", key === "all" ? "" : key);
  const [expanded, setExpanded] = useState<{ requested: string | null; id: string | null } | null>(null);
  const open = expanded?.requested === requestedJob ? expanded.id : requestedJob;
  const pipeline = jobs.data?.pipeline ?? DEFAULT_PIPELINE;

  const matches = (key: FilterKey, j: Job) => FILTERS[key] === null || (FILTERS[key] as readonly string[]).includes(j.state);
  const counts = useMemo(() => Object.fromEntries(FILTER_KEYS.map((k) => [k, all.filter((j) => matches(k, j)).length])) as Record<FilterKey, number>, [all]);
  const visible = all.filter((j) => matches(filter, j));
  // A mismatched deep link can offer account-level navigation only. Never
  // display the other row, resolve a document or pass its IDs to Review.
  const candidate = requestedJob && accountFilter && jobs.isSuccess && jobs.isFetchedAfterMount &&
    jobs.data.jobs.length === 1 && jobs.data.jobs[0]?.id === requestedJob ? jobs.data.jobs[0] : null;
  const owner = candidate?.account_id ? byId.get(candidate.account_id) : undefined;
  const singleStage = requestedJob && visible.length === 1 ? visible[0]?.stage : undefined;
  const perStep = pipeline.map((step) => all.filter((j) => j.pipeline_step === step && !["COMPLETED", "CANCELLED"].includes(j.state)).length);

  return (
    <>
      <PageHeader
        title={x.title}
        description={x.description}
        actions={
          <>
            <label className="acct-select" ref={filterRef} key={accountsStatus === "success" && missing ? "missing" : accountsStatus}
              tabIndex={accountsStatus === "success" ? undefined : -1}>
              <span className="visually-hidden">{x.accountFilter}</span>
              <span className="acct-select__avatar" aria-hidden>
                <ListFilter size={12} />
              </span>
              <select className="acct-select__control" value={accountFilter ?? ""} disabled={accountsStatus !== "success"}
                onChange={(e) => setParam("account", e.target.value)}>
                {accountsStatus !== "success" ? <option value={accountFilter ?? ""}>
                  {accountsStatus === "pending" ? t.common.loading : lang === "ru" ? "Список недоступен" : "List unavailable"}
                </option> : <>
                  {missing && <option value={accountFilter} disabled>{lang === "ru" ? "Недоступен" : "Unavailable"}</option>}
                  <option value="">{x.allAccounts}</option>
                </>}
                {confirmed.map((a) => (
                  <option key={a.slug} value={a.slug}>
                    {a.name}
                  </option>
                ))}
              </select>
            </label>
            <SelfTest />
          </>
        }
      />
      {blocked ? <Card>
        {accountsStatus === "pending" ? <SkeletonRows rows={6} /> : <p role="alert">
          {accountsStatus === "error"
            ? (lang === "ru" ? "Не удалось проверить список аккаунтов. Очередь обновится автоматически."
              : "Could not verify the account list. The queue will refresh automatically.")
            : (lang === "ru" ? "Выбранный аккаунт недоступен. Выберите другой аккаунт или дождитесь обновления."
              : "The selected account is unavailable. Choose another account or wait for a refresh.")}
        </p>}
      </Card> : <div className="stack" ref={listRef}>
        {!requestedJob && <Card title={x.pipeline} icon={<ListOrdered />} meta={x.openPerStage}>
          <div className="stack">
            <JobStepper
              label={x.openPerStageLabel}
              steps={pipeline.map((key, i) => ({ key, label: stageLabel(key), state: perStep[i] ? "active" : "pending", detail: f(x.nOpen, { n: perStep[i] ?? 0 }) }))}
            />
            {perStep.every((n) => n === 0) && <p className="faint" style={{ fontSize: "var(--fs-xs)" }}>{x.noPipeline}</p>}
          </div>
        </Card>}

        <Card flush>
          {requestedJob ? <div className="btn-row" style={{ padding: "var(--s-2)" }}>
            <span>{x.openedJob}</span>
            <Button size="sm" variant="ghost" onClick={() => setParam("job", "")}>{x.clearJob}</Button>
          </div> : <div className="tabs" role="tablist" aria-label={x.filterLabel} style={{ margin: 0, padding: "0 var(--s-2)" }}>
            {FILTER_KEYS.map((key) => (
              <button key={key} role="tab" className="tab" aria-selected={filter === key} onClick={() => setFilter(key)}>
                {x.filters[key]}
                <span className="tab__count">{counts[key] ?? 0}</span>
              </button>
            ))}
          </div>}
          <QueryView
            query={jobs}
            loading={<div style={{ padding: 16 }}><SkeletonRows rows={6} /></div>}
            isEmpty={() => visible.length === 0}
            empty={
              <div style={{ padding: 16 }}>
                <EmptyState icon={<ListOrdered />} title={requestedJob ? x.jobUnavailable : filter === "all" && !accountFilter ? x.empty : x.emptyFilter} compact>
                  {requestedJob ? undefined : filter === "all" && !accountFilter ? x.emptyText : x.emptyFilterText}
                </EmptyState>
                {candidate && owner && owner.slug !== accountFilter && <div className="queue-job-details stack-sm">
                  <strong>{lang === "ru" ? "В очереди указан другой аккаунт" : "Queue returned a different account"} · {owner.name}</strong>
                  {isDailyExport(candidate.stage) && <DailyJobResult job={candidate}/>}
                  {(candidate.stage === MUSE_STAGE || candidate.stage === META_STAGE) &&
                    <MuseAccountLinks slug={owner.slug} external={candidate.stage === META_STAGE}/>}
                </div>}
              </div>
            }
          >
            {() => (
              <div className="table-wrap queue-job-table">
                <table className="table" data-studio-job={!!singleStage && (singleStage === MUSE_STAGE || singleStage === META_STAGE || isDailyExport(singleStage))}>
                  <thead>
                    <tr>
                      <th aria-label={x.expand} />
                      <th>{x.colJob}</th>
                      <th>{x.colProgress}</th>
                      <th>{x.colState}</th>
                      <th className="col-num">{x.colAttempt}</th>
                      <th className="col-num">{x.colUpdated}</th>
                      <th style={{ textAlign: "right" }}>{x.colActions}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {visible.map((job) => (
                      <JobRow
                        key={job.id}
                        job={job}
                        refreshQueue={jobs.refetch}
                        toast={toast}
                        cancelError={cancelError}
                        pipeline={pipeline}
                        accountName={job.account_id === null ? x.factoryJob : byId.get(job.account_id)!.name}
                        accountSlug={job.account_id === null ? undefined : byId.get(job.account_id)?.slug}
                        expanded={open === job.id}
                        onToggle={() => setExpanded({requested: requestedJob, id: open === job.id ? null : job.id})}
                      />
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </QueryView>
        </Card>

        {!requestedJob && <Card title={x.demoPipeline} actions={<DemoBadge short />}>
          <div className="stack">
            <JobStepper
              label={x.demoPipelineLabel}
              steps={[
                { key: "discover", label: stageLabel("discover"), state: "done", detail: x.demoDetails.candidates },
                { key: "ingest", label: stageLabel("ingest"), state: "done", detail: x.demoDetails.ingest },
                { key: "transcribe", label: stageLabel("transcribe"), state: "active", detail: x.demoDetails.transcribe },
                { key: "analyze", label: stageLabel("analyze"), state: "pending" },
                { key: "render", label: stageLabel("render"), state: "pending" },
                { key: "publish", label: stageLabel("publish"), state: "pending" },
              ]}
            />
            <p className="faint" style={{ fontSize: "var(--fs-xs)" }}>{x.demoNote}</p>
          </div>
        </Card>}
      </div>}
    </>
  );
}
