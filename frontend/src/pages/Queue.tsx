import { ChevronDown, ChevronRight, FlaskConical, ListOrdered, Pause, RotateCcw, X } from "lucide-react";
import { Fragment, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { errorMessage } from "../api/client";
import { useDiagnosticJob, useJobAction, useJobs } from "../api/hooks";
import type { Job, JobState } from "../api/types";
import { ConfirmButton } from "../components/ConfirmButton";
import { JobStepper, type StepState, stepsFor } from "../components/JobStepper";
import { PageHeader } from "../components/PageHeader";
import { Popover } from "../components/Popover";
import { Button, Card, Chip, DemoBadge, Field, JobStateBadge, Segmented, SkeletonRows, Tooltip } from "../components/primitives";
import { EmptyState, QueryView } from "../components/states";
import { useToast } from "../components/Toast";
import { ago, dateTime, shortId } from "../lib/format";

const FILTERS = {
  all: { label: "All", states: null },
  active: { label: "Active", states: ["LEASED", "RUNNING"] },
  waiting: { label: "Waiting", states: ["QUEUED", "RETRY_SCHEDULED", "WAITING_RESOURCE", "WAITING_APPROVAL", "WAITING_QUOTA"] },
  problems: { label: "Problems", states: ["FAILED", "DEAD_LETTER", "PUBLISH_STATUS_UNKNOWN"] },
  done: { label: "Done", states: ["COMPLETED", "CANCELLED"] },
} as const satisfies Record<string, { label: string; states: readonly JobState[] | null }>;

type FilterKey = keyof typeof FILTERS;

const CANCELLABLE: JobState[] = ["QUEUED", "LEASED", "RUNNING", "RETRY_SCHEDULED", "WAITING_RESOURCE", "WAITING_APPROVAL", "WAITING_QUOTA", "DEAD_LETTER"];
const RETRYABLE: JobState[] = ["FAILED", "DEAD_LETTER"];

function stepStateFor(state: JobState): StepState {
  if (state === "COMPLETED") return "done";
  if (state === "FAILED" || state === "DEAD_LETTER") return "failed";
  if (state === "RUNNING" || state === "LEASED") return "active";
  return "waiting";
}

function SelfTest() {
  const diag = useDiagnosticJob();
  const toast = useToast();
  const [stage, setStage] = useState<"noop" | "sleep" | "fail" | "gpu_hold">("sleep");
  const [seconds, setSeconds] = useState(10);
  return (
    <Popover
      label="Queue a self-test job"
      align="end"
      triggerClassName="btn"
      trigger={
        <>
          <FlaskConical /> Self-test
        </>
      }
    >
      {(close) => (
        <div className="stop-panel">
          <div className="stop-panel__title">Queue a diagnostic job</div>
          <p className="faint">Runs through the real queue and workers. Useful to see leases, retries and the GPU lock at work.</p>
          <Field label="Kind">
            <Segmented
              name="diag"
              label="Diagnostic kind"
              value={stage}
              onChange={setStage}
              options={[
                { value: "sleep", label: "Sleep" },
                { value: "noop", label: "No-op" },
                { value: "fail", label: "Fail" },
                { value: "gpu_hold", label: "GPU" },
              ]}
            />
          </Field>
          {(stage === "sleep" || stage === "gpu_hold") && (
            <Field label="Seconds">
              <Segmented name="secs" label="Seconds" value={seconds} onChange={setSeconds} options={[5, 10, 30, 60].map((s) => ({ value: s, label: `${s}s` }))} />
            </Field>
          )}
          <div className="btn-row" style={{ justifyContent: "flex-end" }}>
            <Button size="sm" variant="ghost" onClick={close}>
              Cancel
            </Button>
            <Button
              size="sm"
              variant="primary"
              disabled={diag.isPending}
              onClick={() =>
                diag.mutate(
                  { stage, seconds },
                  {
                    onSuccess: (r) => {
                      toast("ok", "Self-test queued", `Job ${shortId(r.job_id)} runs when a worker is online.`);
                      close();
                    },
                    onError: (e) => toast("error", "Not queued", errorMessage(e)),
                  },
                )
              }
            >
              Queue job
            </Button>
          </div>
        </div>
      )}
    </Popover>
  );
}

function JobDetails({ job }: { job: Job }) {
  return (
    <div className="grid grid-2" style={{ padding: "var(--s-4)", background: "var(--surface-0)" }}>
      <dl className="kv">
        <dt>Job ID</dt>
        <dd className="mono">{job.id}</dd>
        <dt>Resource</dt>
        <dd className="mono">{job.resource_class}</dd>
        <dt>Created</dt>
        <dd>{dateTime(job.created_at)}</dd>
        <dt>Started</dt>
        <dd>{dateTime(job.started_at)}</dd>
        <dt>Finished</dt>
        <dd>{dateTime(job.finished_at)}</dd>
        <dt>Next attempt</dt>
        <dd>{job.state === "RETRY_SCHEDULED" || job.state === "WAITING_RESOURCE" ? dateTime(job.next_attempt_at) : "—"}</dd>
        <dt>Worker</dt>
        <dd className="mono">{job.lease_owner ? shortId(job.lease_owner) : "—"}</dd>
      </dl>
      <div className="stack-sm">
        {job.last_error && (
          <div>
            <span className="eyebrow">Last error {job.error_class && `· ${job.error_class}`}</span>
            <pre className="mono" style={{ margin: "6px 0 0", whiteSpace: "pre-wrap", fontSize: "var(--fs-xs)", color: "#ffb4b6" }}>{job.last_error}</pre>
          </div>
        )}
        {job.result && (
          <div>
            <span className="eyebrow">Result</span>
            <pre className="mono" style={{ margin: "6px 0 0", whiteSpace: "pre-wrap", fontSize: "var(--fs-xs)", color: "var(--text-2)" }}>
              {JSON.stringify(job.result, null, 2)}
            </pre>
          </div>
        )}
        {!job.last_error && !job.result && <span className="faint">No result yet.</span>}
      </div>
    </div>
  );
}

function JobRow({ job, pipeline, expanded, onToggle }: { job: Job; pipeline: string[]; expanded: boolean; onToggle: () => void }) {
  const action = useJobAction();
  const toast = useToast();
  const run = (kind: "cancel" | "retry") =>
    action.mutate(
      { id: job.id, action: kind },
      {
        onSuccess: () => toast("ok", kind === "cancel" ? "Job cancelled" : "Job queued again", shortId(job.id)),
        onError: (e) => toast("error", kind === "cancel" ? "Not cancelled" : "Not retried", errorMessage(e)),
      },
    );
  return (
    <Fragment>
      <tr>
        <td style={{ width: 32, paddingRight: 0 }}>
          <Button size="sm" variant="ghost" iconOnly icon={expanded ? <ChevronDown /> : <ChevronRight />} onClick={onToggle} aria-expanded={expanded}>
            Details for {job.id}
          </Button>
        </td>
        <td>
          <div className="mono" style={{ fontSize: "var(--fs-sm)" }}>{job.stage}</div>
          <div className="faint mono" style={{ fontSize: "var(--fs-2xs)" }}>{shortId(job.id)} · {job.resource_class}</div>
        </td>
        <td>
          {job.pipeline_step ? (
            <JobStepper compact steps={stepsFor(pipeline, job.pipeline_step, stepStateFor(job.state))} />
          ) : (
            <Chip>Diagnostic</Chip>
          )}
        </td>
        <td>
          <JobStateBadge state={job.state} />
        </td>
        <td className="col-num">
          {job.attempts}/{job.max_attempts}
        </td>
        <td className="col-num faint">{ago(job.updated_at)}</td>
        <td>
          <div className="btn-row" style={{ justifyContent: "flex-end", flexWrap: "nowrap" }}>
            {RETRYABLE.includes(job.state) && (
              <Button size="sm" icon={<RotateCcw />} onClick={() => run("retry")} disabled={action.isPending}>
                Retry
              </Button>
            )}
            <Tooltip content="Pausing a single job arrives with pipelines (Phase 5)" align="end">
              <Button size="sm" variant="ghost" iconOnly icon={<Pause />} disabled>
                Pause
              </Button>
            </Tooltip>
            {CANCELLABLE.includes(job.state) && (
              <ConfirmButton icon={<X />} prompt="Cancel job?" confirmLabel="Cancel job" variant="ghost" onConfirm={() => run("cancel")}>
                Cancel
              </ConfirmButton>
            )}
          </div>
        </td>
      </tr>
      {expanded && (
        <tr>
          <td colSpan={7} style={{ padding: 0 }}>
            <JobDetails job={job} />
          </td>
        </tr>
      )}
    </Fragment>
  );
}

export function Queue() {
  const jobs = useJobs(200);
  const [params, setParams] = useSearchParams();
  const requested = params.get("filter");
  const filter: FilterKey = requested && requested in FILTERS ? (requested as FilterKey) : "all";
  const setFilter = (key: FilterKey) => setParams(key === "all" ? {} : { filter: key }, { replace: true });
  const [open, setOpen] = useState<string | null>(null);
  const all = jobs.data?.jobs ?? [];
  const pipeline = jobs.data?.pipeline ?? ["discover", "ingest", "transcribe", "analyze", "render", "publish"];

  const counts = useMemo(() => {
    const out = {} as Record<FilterKey, number>;
    for (const [key, f] of Object.entries(FILTERS) as [FilterKey, (typeof FILTERS)[FilterKey]][]) {
      out[key] = f.states ? all.filter((j) => (f.states as readonly string[]).includes(j.state)).length : all.length;
    }
    return out;
  }, [all]);

  const visible = FILTERS[filter].states ? all.filter((j) => (FILTERS[filter].states as readonly string[]).includes(j.state)) : all;
  const perStep = pipeline.map((step) => all.filter((j) => j.pipeline_step === step && !["COMPLETED", "CANCELLED"].includes(j.state)).length);

  return (
    <>
      <PageHeader
        title="Queue"
        description="Every job the factory has, straight from the database. Workers lease jobs, send heartbeats and write results; this page only reads and asks."
        actions={<SelfTest />}
      />
      <div className="stack">
        <Card title="Pipeline" icon={<ListOrdered />} meta="open jobs per stage">
          <div className="stack">
            <JobStepper
              label="Open jobs per pipeline stage"
              steps={pipeline.map((key, i) => ({
                key,
                label: key,
                state: perStep[i] ? "active" : "pending",
                detail: `${perStep[i]} open`,
              }))}
            />
            {perStep.every((n) => n === 0) && (
              <p className="faint" style={{ fontSize: "var(--fs-xs)" }}>
                No pipeline jobs yet. Discovery (Phase 5) creates the first ones; until then you can run self-tests.
              </p>
            )}
          </div>
        </Card>

        <Card flush>
          <div className="tabs" role="tablist" aria-label="Filter jobs" style={{ margin: 0, padding: "0 var(--s-2)" }}>
            {(Object.keys(FILTERS) as FilterKey[]).map((key) => (
              <button key={key} role="tab" className="tab" aria-selected={filter === key} onClick={() => setFilter(key)}>
                {FILTERS[key].label}
                <span className="tab__count">{counts[key] ?? 0}</span>
              </button>
            ))}
          </div>
          <QueryView
            query={jobs}
            loading={<div style={{ padding: 16 }}><SkeletonRows rows={6} /></div>}
            isEmpty={() => visible.length === 0}
            empty={
              <div style={{ padding: 16 }}>
                <EmptyState icon={<ListOrdered />} title={filter === "all" ? "The queue is empty" : `No ${FILTERS[filter].label.toLowerCase()} jobs`} compact>
                  {filter === "all" ? "Queue a self-test to watch a job go through the workers." : "Try another filter."}
                </EmptyState>
              </div>
            }
          >
            {() => (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th aria-label="Expand" />
                      <th>Job</th>
                      <th>Progress</th>
                      <th>State</th>
                      <th className="col-num">Attempt</th>
                      <th className="col-num">Updated</th>
                      <th style={{ textAlign: "right" }}>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {visible.map((job) => (
                      <JobRow key={job.id} job={job} pipeline={pipeline} expanded={open === job.id} onToggle={() => setOpen(open === job.id ? null : job.id)} />
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </QueryView>
        </Card>

        <Card title="How a pipeline job will look" actions={<DemoBadge label="Demo" />}>
          <div className="stack">
            <JobStepper
              label="Demo pipeline"
              steps={[
                { key: "discover", label: "discover", state: "done", detail: "30 candidates" },
                { key: "ingest", label: "ingest", state: "done", detail: "1080p · 42 min" },
                { key: "transcribe", label: "transcribe", state: "active", detail: "GPU · 61%" },
                { key: "analyze", label: "analyze", state: "pending" },
                { key: "render", label: "render", state: "pending" },
                { key: "publish", label: "publish", state: "pending" },
              ]}
            />
            <p className="faint" style={{ fontSize: "var(--fs-xs)" }}>
              Sample only. Real pipeline jobs use the same component with their live state.
            </p>
          </div>
        </Card>
      </div>
    </>
  );
}
