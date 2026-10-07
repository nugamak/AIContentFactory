import { CirclePause, CirclePlay, Pencil, Play, Plus, Save, Trash2, X } from "lucide-react";
import { type FormEvent, useMemo, useState } from "react";
import { runIsActive, useCreateProfile, useStartRun, useUpdateProfile } from "../../api/hooks";
import type { DiscoveryOverview, DiscoveryProfile, ProfileParams } from "../../api/types";
import { ConfirmButton } from "../../components/ConfirmButton";
import { Badge, Button, Card, Chip, Field, Segmented, Tooltip } from "../../components/primitives";
import { EmptyState } from "../../components/states";
import { useToast } from "../../components/Toast";
import { useI18n } from "../../i18n";
import { CONTENT_LANGUAGE, splitWords, useFmt } from "../../lib/format";
import { RunStateBadge, useDiscoveryText } from "./common";

const FRESHNESS = [1, 3, 7, 14, 30, 90] as const;
const DURATIONS: ProfileParams["duration"][] = ["any", "short", "medium", "long"];
const ORDERS: ProfileParams["order"][] = ["relevance", "date", "viewCount"];
const CHANNEL_ID = /^UC[A-Za-z0-9_-]{22}$/;
const TIME = /^([01]\d|2[0-3]):[0-5]\d$/;

/** Why a profile cannot run right now, or null when it can. */
export function useRunBlocker(overview: DiscoveryOverview, profile: DiscoveryProfile): string | null {
  const { t } = useI18n();
  const x = t.discovery;
  const { SEARCH: search, DEFAULT: units } = overview.youtube.quota.buckets;
  if (!overview.youtube.ready) return x.code.NO_CREDENTIAL;
  if (profile.status !== "ACTIVE") return x.code.PROFILE_NOT_ACTIVE;
  if (overview.runs.some((r) => r.profile_id === profile.id && runIsActive(r))) return x.code.RUN_IN_PROGRESS;
  if (search.provider_exhausted || units.provider_exhausted) return x.code.PROVIDER_QUOTA_EXHAUSTED;
  if (search.left <= 0) return x.code.FACTORY_ALLOWANCE_EXHAUSTED;
  // Searching without units to read the videos would spend search calls for nothing; the server refuses too.
  if (units.left <= 0) return x.unitsOutText;
  if (profile.quota_today.left <= 0) return x.code.PROFILE_ALLOCATION_EXHAUSTED;
  return null;
}

export function RunButton({
  overview,
  profile,
  onStarted,
  variant = "primary",
}: {
  overview: DiscoveryOverview;
  profile: DiscoveryProfile;
  onStarted: (runId: string) => void;
  variant?: "primary" | "default";
}) {
  const { t, f } = useI18n();
  const x = t.discovery;
  const text = useDiscoveryText();
  const toast = useToast();
  const start = useStartRun(overview.account.slug);
  const blocker = useRunBlocker(overview, profile);
  const button = (
    <Button
      variant={variant}
      icon={<Play />}
      disabled={Boolean(blocker) || start.isPending}
      aria-label={`${x.runNow} · ${profile.name}`}
      onClick={() =>
        start.mutate(profile.id, {
          onSuccess: (run) => {
            toast("ok", x.runQueued, f(x.runQueuedDetail, { profile: profile.name, n: profile.params.queries.length * profile.params.pages_per_query }));
            onStarted(run.id);
          },
          onError: (err) => toast("error", x.runNotStarted, text.error(err)),
        })
      }
    >
      {x.runNow}
    </Button>
  );
  return blocker ? <Tooltip content={blocker}>{button}</Tooltip> : button;
}

/* ---------------- form ---------------- */

interface Draft {
  name: string;
  queries: string;
  language: string;
  region: string;
  freshness: number;
  duration: ProfileParams["duration"];
  order: ProfileParams["order"];
  perPage: string;
  pages: string;
  allocation: string;
  minViews: string;
  negative: string;
  excluded: string;
  schedule: ProfileParams["schedule"];
  time: string;
}

function toDraft(name: string, p: ProfileParams): Draft {
  return {
    name,
    queries: p.queries.join("\n"),
    language: p.language ?? "",
    region: p.region ?? "",
    freshness: p.freshness_days,
    duration: p.duration,
    order: p.order,
    perPage: String(p.results_per_query),
    pages: String(p.pages_per_query),
    allocation: String(p.daily_search_allocation),
    minViews: String(p.min_views),
    negative: p.negative_keywords.join(", "),
    excluded: p.excluded_channel_ids.join(", "),
    schedule: p.schedule,
    time: p.schedule_time,
  };
}

/** When the account's settings cannot seed a valid plan, start from its niche and the server's defaults. */
function fallbackParams(overview: DiscoveryOverview): ProfileParams {
  return {
    queries: [(overview.account.niche || overview.account.name).slice(0, 100)],
    language: null,
    region: null,
    freshness_days: 7,
    duration: "any",
    order: "relevance",
    results_per_query: Math.min(25, overview.youtube.limits.max_results_per_page),
    pages_per_query: 1,
    daily_search_allocation: Math.max(1, Math.min(20, overview.youtube.factory_allowance)),
    min_views: 0,
    negative_keywords: [],
    excluded_channel_ids: [],
    schedule: "MANUAL",
    schedule_time: "09:00",
  };
}

const int = (s: string) => (/^\d+$/.test(s.trim()) ? Number(s.trim()) : NaN);

function ProfileForm({
  overview,
  profile,
  onDone,
}: {
  overview: DiscoveryOverview;
  profile: DiscoveryProfile | null;
  onDone: () => void;
}) {
  const { t, f } = useI18n();
  const x = t.discovery;
  const p = x.profile;
  const text = useDiscoveryText();
  const toast = useToast();
  const slug = overview.account.slug;
  const create = useCreateProfile(slug);
  const update = useUpdateProfile(slug);
  const limits = overview.youtube.limits;
  const allowance = overview.youtube.factory_allowance;
  const [d, setD] = useState<Draft>(() => (profile ? toDraft(profile.name, profile.params) : toDraft(x.profile.namePlaceholder, overview.defaults ?? fallbackParams(overview))));
  const set = <K extends keyof Draft>(key: K, value: Draft[K]) => setD((prev) => ({ ...prev, [key]: value }));

  const queries = useMemo(() => d.queries.split("\n").map((q) => q.trim()).filter(Boolean), [d.queries]);
  const negative = splitWords(d.negative);
  const excluded = splitWords(d.excluded);
  const perPage = int(d.perPage);
  const pages = int(d.pages);
  const allocation = int(d.allocation);
  const minViews = int(d.minViews);
  const ownReserve = profile?.status === "ACTIVE" ? profile.params.daily_search_allocation : 0;
  const free = Math.max(0, allowance - overview.youtube.allocated_active + ownReserve);
  const perRun = queries.length * (Number.isFinite(pages) ? pages : 1);

  const range = (v: number, a: number, b: number) => (!Number.isInteger(v) || v < a || v > b ? f(p.between, { a, b }) : null);
  const errors = {
    name: d.name.trim() ? null : p.required,
    queries:
      queries.length === 0 ? p.required : queries.length > limits.max_queries ? f(p.atMost, { n: limits.max_queries }) : queries.some((q) => q.length > 100) ? f(p.atMost, { n: 100 }) : null,
    region: d.region && !/^[A-Z]{2}$/.test(d.region) ? p.invalidRegion : null,
    perPage: range(perPage, 1, limits.max_results_per_page),
    pages: range(pages, 1, limits.max_pages_per_query),
    allocation: range(allocation, 1, allowance) ?? (perRun > allocation ? f(p.perRunTooMany, { n: perRun, allocation }) : null),
    minViews: range(minViews, 0, 1_000_000_000_000),
    negative: negative.length > 30 ? f(p.atMost, { n: 30 }) : null,
    excluded: excluded.length > 50 ? f(p.atMost, { n: 50 }) : excluded.some((c) => !CHANNEL_ID.test(c)) ? p.invalidChannel : null,
    time: d.schedule === "DAILY" && !TIME.test(d.time) ? p.invalidTime : null,
  };
  const invalid = Object.values(errors).some(Boolean);
  const pending = create.isPending || update.isPending;

  const params = (): ProfileParams => ({
    queries,
    language: d.language || null,
    region: d.region || null,
    freshness_days: d.freshness,
    duration: d.duration,
    order: d.order,
    results_per_query: perPage,
    pages_per_query: pages,
    daily_search_allocation: allocation,
    min_views: minViews,
    negative_keywords: negative,
    excluded_channel_ids: excluded,
    schedule: d.schedule,
    schedule_time: TIME.test(d.time) ? d.time : "09:00",
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (invalid || pending) return;
    const opts = {
      onSuccess: () => {
        toast("ok", profile ? p.saved : p.created, d.name.trim());
        onDone();
      },
      onError: (err: unknown) => toast("error", p.notSaved, text.error(err)),
    };
    if (profile) update.mutate({ id: profile.id, expected_version: profile.version, name: d.name.trim(), params: params() }, opts);
    else create.mutate({ name: d.name.trim(), params: params() }, opts);
  };

  const freshness: number[] = FRESHNESS.includes(d.freshness as (typeof FRESHNESS)[number]) ? [...FRESHNESS] : [...FRESHNESS, d.freshness].sort((a, b) => a - b);
  const languages = d.language && !CONTENT_LANGUAGE[d.language] ? [...Object.keys(CONTENT_LANGUAGE), d.language] : Object.keys(CONTENT_LANGUAGE);
  const id = (name: string) => `${profile?.id ?? "new"}-${name}`;

  return (
    <Card flush title={profile ? f(p.editTitle, { name: profile.name }) : p.new} className="reveal">
      <form onSubmit={submit} aria-label={profile ? f(p.editTitle, { name: profile.name }) : p.new}>
        <div className="form-section">
          <div className="grid grid-2">
            <Field label={p.name} htmlFor={id("name")} error={errors.name}>
              <input id={id("name")} name="name" className="input" maxLength={80} autoComplete="off" value={d.name} onChange={(e) => set("name", e.target.value)} />
            </Field>
            <Field label={p.language} htmlFor={id("lang")}>
              <select id={id("lang")} name="language" className="select" value={d.language} onChange={(e) => set("language", e.target.value)} translate="no">
                <option value="">{p.anyLanguage}</option>
                {languages.map((code) => (
                  <option key={code} value={code}>
                    {CONTENT_LANGUAGE[code] ?? code}
                  </option>
                ))}
              </select>
            </Field>
          </div>
          <Field label={p.queries} htmlFor={id("queries")} error={errors.queries} hint={f(p.queriesHint, { n: limits.max_queries })}>
            <textarea id={id("queries")} name="queries" className="textarea" rows={4} spellCheck={false} value={d.queries} onChange={(e) => set("queries", e.target.value)} />
          </Field>
        </div>

        <div className="form-section">
          <div className="grid grid-2">
            <Field label={p.freshness} htmlFor={id("fresh")}>
              <select id={id("fresh")} name="freshness_days" className="select" value={d.freshness} onChange={(e) => set("freshness", Number(e.target.value))}>
                {freshness.map((n) => (
                  <option key={n} value={n}>
                    {f(p.days, { n })}
                  </option>
                ))}
              </select>
            </Field>
            <Field label={p.region} htmlFor={id("region")} error={errors.region} hint={p.regionHint}>
              <input id={id("region")} name="region" className="input input--mono" maxLength={2} autoComplete="off" value={d.region} onChange={(e) => set("region", e.target.value.toUpperCase())} />
            </Field>
          </div>
          <Field label={p.duration}>
            <Segmented name={id("duration")} label={p.duration} value={d.duration} options={DURATIONS.map((v) => ({ value: v, label: p.durationOpt[v] }))} onChange={(v) => set("duration", v)} />
          </Field>
          <div className="grid grid-3">
            <Field label={p.order} htmlFor={id("order")}>
              <select id={id("order")} name="order" className="select" value={d.order} onChange={(e) => set("order", e.target.value as ProfileParams["order"])}>
                {ORDERS.map((o) => (
                  <option key={o} value={o}>
                    {p.orderOpt[o]}
                  </option>
                ))}
              </select>
            </Field>
            <Field label={p.perPage} htmlFor={id("per")} error={errors.perPage}>
              <input id={id("per")} name="results_per_query" className="input input--mono" inputMode="numeric" autoComplete="off" value={d.perPage} onChange={(e) => set("perPage", e.target.value)} />
            </Field>
            <Field label={p.pages} htmlFor={id("pages")} error={errors.pages}>
              <input id={id("pages")} name="pages_per_query" className="input input--mono" inputMode="numeric" autoComplete="off" value={d.pages} onChange={(e) => set("pages", e.target.value)} />
            </Field>
          </div>
          <div className="grid grid-2">
            <Field label={p.allocation} htmlFor={id("alloc")} error={errors.allocation} hint={`${f(p.allocationHint, { allowance, free })} ${f(p.perRun, { n: perRun })}`}>
              <input id={id("alloc")} name="daily_search_allocation" className="input input--mono" inputMode="numeric" autoComplete="off" value={d.allocation} onChange={(e) => set("allocation", e.target.value)} />
            </Field>
            <Field label={p.minViews} htmlFor={id("minv")} error={errors.minViews}>
              <input id={id("minv")} name="min_views" className="input input--mono" inputMode="numeric" autoComplete="off" value={d.minViews} onChange={(e) => set("minViews", e.target.value)} />
            </Field>
          </div>
        </div>

        <div className="form-section">
          <div className="grid grid-2">
            <Field label={p.negative} htmlFor={id("neg")} error={errors.negative} hint={p.negativeHint}>
              <input id={id("neg")} name="negative_keywords" className="input" spellCheck={false} autoComplete="off" value={d.negative} onChange={(e) => set("negative", e.target.value)} />
            </Field>
            <Field label={p.excluded} htmlFor={id("excl")} error={errors.excluded} hint={p.excludedHint}>
              <input id={id("excl")} name="excluded_channel_ids" className="input input--mono" spellCheck={false} autoComplete="off" value={d.excluded} onChange={(e) => set("excluded", e.target.value)} />
            </Field>
          </div>
          <Field label={p.schedule}>
            <Segmented name={id("schedule")} label={p.schedule} value={d.schedule} options={(["MANUAL", "DAILY"] as const).map((v) => ({ value: v, label: p.scheduleOpt[v] }))} onChange={(v) => set("schedule", v)} />
          </Field>
          {d.schedule === "DAILY" && (
            <Field label={p.time} htmlFor={id("time")} error={errors.time} hint={f(p.timeHint, { tz: overview.account.time_zone })}>
              <input id={id("time")} name="schedule_time" type="time" className="input input--mono" style={{ maxWidth: 140 }} value={d.time} onChange={(e) => set("time", e.target.value)} />
            </Field>
          )}
        </div>

        <div className="sticky-actions sticky-actions--end">
          <div className="btn-row">
            <Button icon={<X />} onClick={onDone}>
              {t.common.cancel}
            </Button>
            <Button type="submit" variant="primary" icon={<Save />} disabled={invalid || pending}>
              {pending ? t.common.saving : profile ? p.save : p.create}
            </Button>
          </div>
        </div>
      </form>
    </Card>
  );
}

/* ---------------- one profile ---------------- */

function ProfileCard({
  overview,
  profile,
  onEdit,
  onShowRun,
}: {
  overview: DiscoveryOverview;
  profile: DiscoveryProfile;
  onEdit: () => void;
  onShowRun: (runId: string) => void;
}) {
  const { t, f } = useI18n();
  const fmt = useFmt();
  const x = t.discovery;
  const p = x.profile;
  const text = useDiscoveryText();
  const toast = useToast();
  const update = useUpdateProfile(overview.account.slug);
  const prm = profile.params;
  const paused = profile.status === "PAUSED";

  const setStatus = (status: "ACTIVE" | "PAUSED" | "ARCHIVED", done: string) =>
    update.mutate(
      { id: profile.id, expected_version: profile.version, status },
      { onSuccess: () => toast("ok", done, profile.name), onError: (err) => toast("error", p.notSaved, text.error(err)) },
    );

  return (
    <Card
      title={profile.name}
      meta={
        <Badge tone={paused ? "warn" : "ok"} title={profile.status}>
          {p.status[profile.status]}
        </Badge>
      }
      footer={
        <div className="row-between wrap" style={{ width: "100%" }}>
          <RunButton overview={overview} profile={profile} onStarted={onShowRun} />
          <div className="btn-row">
            <Button size="sm" icon={<Pencil />} onClick={onEdit}>
              {p.edit}
            </Button>
            <Button size="sm" icon={paused ? <CirclePlay /> : <CirclePause />} disabled={update.isPending} onClick={() => setStatus(paused ? "ACTIVE" : "PAUSED", paused ? p.resumed : p.paused)}>
              {paused ? p.resume : p.pause}
            </Button>
            <ConfirmButton icon={<Trash2 />} prompt={p.deletePrompt} confirmLabel={p.delete} disabled={update.isPending} onConfirm={() => setStatus("ARCHIVED", p.deleted)}>
              {p.delete}
            </ConfirmButton>
          </div>
        </div>
      }
    >
      <div className="stack-sm">
        <div className="chip-list" aria-label={p.queries}>
          {prm.queries.map((q) => (
            <Chip key={q}>{q}</Chip>
          ))}
        </div>
        <dl className="kv">
          <dt>{p.schedule}</dt>
          <dd>{prm.schedule === "DAILY" ? f(p.daily, { time: prm.schedule_time, tz: overview.account.time_zone }) : p.manual}</dd>
          <dt>{p.freshness}</dt>
          <dd>
            {f(p.days, { n: prm.freshness_days })} · {prm.language ? (CONTENT_LANGUAGE[prm.language] ?? prm.language) : p.anyLanguage}
            {prm.region ? ` · ${prm.region}` : ""} · {p.durationOpt[prm.duration]} · {p.orderOpt[prm.order]}
          </dd>
          <dt>{p.allocation}</dt>
          <dd>
            {f(p.quotaToday, { used: profile.quota_today.used, allocation: profile.quota_today.allocation })}
            <span className="faint"> · {f(p.perRun, { n: prm.queries.length * prm.pages_per_query })}</span>
          </dd>
          {prm.negative_keywords.length > 0 && (
            <>
              <dt>{p.negative}</dt>
              <dd>{prm.negative_keywords.join(", ")}</dd>
            </>
          )}
          <dt>{p.lastRunTitle}</dt>
          <dd>
            {profile.last_run ? (
              <span className="row wrap">
                <RunStateBadge state={profile.last_run.state} />
                <button type="button" className="link-button" onClick={() => onShowRun(profile.last_run!.id)}>
                  {f(p.lastRun, { ago: fmt.ago(profile.last_run.created_at) })}
                </button>
              </span>
            ) : (
              <span className="faint">{p.neverRun}</span>
            )}
          </dd>
        </dl>
        {paused && <p className="faint" style={{ fontSize: "var(--fs-xs)" }}>{p.pausedNote}</p>}
      </div>
    </Card>
  );
}

/* ---------------- tab ---------------- */

export function Profiles({
  overview,
  creating,
  setCreating,
  onShowRun,
}: {
  overview: DiscoveryOverview;
  creating: boolean;
  setCreating: (on: boolean) => void;
  onShowRun: (runId: string) => void;
}) {
  const { t, f } = useI18n();
  const x = t.discovery;
  const [editing, setEditing] = useState<string | null>(null);
  const yt = overview.youtube;

  return (
    <div className="stack">
      <div className="row-between wrap">
        <p className="faint" style={{ fontSize: "var(--fs-sm)" }}>
          {f(x.status.allocated, { n: yt.allocated_active, allowance: yt.factory_allowance })}
        </p>
        {!creating && (
          <Button variant="primary" icon={<Plus />} onClick={() => setCreating(true)}>
            {x.profile.new}
          </Button>
        )}
      </div>
      {creating && <ProfileForm overview={overview} profile={null} onDone={() => setCreating(false)} />}
      {overview.profiles.length === 0 && !creating && (
        <Card>
          <EmptyState title={x.noProfile} action={<Button variant="primary" icon={<Plus />} onClick={() => setCreating(true)}>{x.createProfile}</Button>}>
            {x.noProfileText}
          </EmptyState>
        </Card>
      )}
      {overview.profiles.map((p) =>
        editing === p.id ? (
          <ProfileForm key={`${p.id}-${p.version}`} overview={overview} profile={p} onDone={() => setEditing(null)} />
        ) : (
          <ProfileCard key={p.id} overview={overview} profile={p} onEdit={() => setEditing(p.id)} onShowRun={onShowRun} />
        ),
      )}
    </div>
  );
}
