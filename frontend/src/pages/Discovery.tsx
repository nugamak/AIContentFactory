import { CircleStop, Clock, Compass, FlaskConical, Info, Rocket, Save, Search, Sparkles, Wand2 } from "lucide-react";
import { type FormEvent, type ReactNode, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { errorMessage } from "../api/client";
import { type DiscoveryChanges, useDisableOverride, useManualSearch, useSetTopic, useUpdateDiscovery } from "../api/hooks";
import type { Account, DiscoveryMode, OverrideScope, SourceType } from "../api/types";
import { ConfirmButton } from "../components/ConfirmButton";
import { PageHeader } from "../components/PageHeader";
import { Badge, Button, Callout, Card, Field, Segmented, SkeletonRows, Tooltip } from "../components/primitives";
import { EmptyState } from "../components/states";
import { useToast } from "../components/Toast";
import { useCurrentAccount } from "../layout/AccountContext";
import { LANGUAGE_LABEL, MODE_LABEL, SCOPE_LABEL, SOURCE_LABEL, splitWords, until } from "../lib/format";

const SOURCE_CHOICES: SourceType[] = ["STANDARD_VIDEO", "LONG_FORM_VIDEO", "STREAM_VOD", "LIVE_STREAM", "SHORT"];
const FRESHNESS = [
  { value: 1, label: "24 hours" },
  { value: 3, label: "3 days" },
  { value: 7, label: "7 days" },
  { value: 30, label: "30 days" },
];
const SCOPES: OverrideScope[] = ["THIS_RUN_ONLY", "HOURS_24", "DAYS_7", "UNTIL_DISABLED"];

const MODE_TEXT: Record<DiscoveryMode, string> = {
  AUTO_DISCOVERY: "Finds the best fresh sources for the niche on its own. No topic needed.",
  SPECIFIC_TOPIC: "Focus on one game, dish or event for a while, then fall back.",
  TREND_WATCH: "Follows what is rising right now in the niche.",
  MANUAL_SEARCH: "Describe in your own words what to find, once.",
};

const PHASE5 = "The discovery engine arrives in Phase 5. Your settings are saved now and used from the first run.";

/** Which mode the account is effectively in, and which temporary request put it there. */
function currentMode(account: Account): DiscoveryMode {
  return account.discovery.mode;
}

function sameList(a: readonly string[], b: readonly string[]): boolean {
  return a.length === b.length && a.every((x, i) => x === b[i]);
}

function DisabledRun({ icon, label }: { icon: ReactNode; label: string }) {
  return (
    <Tooltip content={PHASE5}>
      <Button icon={icon} disabled aria-disabled>
        {label}
      </Button>
    </Tooltip>
  );
}

/* ---------------- permanent settings: AUTO / TREND ---------------- */

function PersistentSettings({ account, mode }: { account: Account; mode: "AUTO_DISCOVERY" | "TREND_WATCH" }) {
  const d = account.discovery;
  const update = useUpdateDiscovery(account.slug);
  const toast = useToast();
  const [sources, setSources] = useState<SourceType[]>(d.source_types);
  const [freshness, setFreshness] = useState(d.freshness_days);
  const [limit, setLimit] = useState(String(d.candidate_limit));
  const [target, setTarget] = useState(String(account.daily_target));
  const [language, setLanguage] = useState(d.languages[0] ?? "en");
  const [keywords, setKeywords] = useState(d.keywords.join(", "));
  const [negative, setNegative] = useState(d.negative_keywords.join(", "));

  const limitNum = Number(limit);
  const targetNum = Number(target);
  const limitError = !Number.isInteger(limitNum) || limitNum < 1 || limitNum > 500 ? "Between 1 and 500" : null;
  const targetError = !Number.isInteger(targetNum) || targetNum < 0 || targetNum > 100 ? "Between 0 and 100" : null;
  const sourcesError = sources.length === 0 ? "Pick at least one source type" : null;

  const changes = useMemo(() => {
    const c: DiscoveryChanges = {};
    if (mode !== d.base_mode) c.mode = mode;
    if (!sameList(sources, d.source_types)) c.source_types = sources;
    if (freshness !== d.freshness_days) c.freshness_days = freshness;
    if (!limitError && limitNum !== d.candidate_limit) c.candidate_limit = limitNum;
    if (!targetError && targetNum !== account.daily_target) c.daily_target = targetNum;
    if (language !== (d.languages[0] ?? "en")) c.languages = [language];
    const kw = splitWords(keywords);
    if (!sameList(kw, d.keywords)) c.keywords = kw;
    const neg = splitWords(negative);
    if (!sameList(neg, d.negative_keywords)) c.negative_keywords = neg;
    return c;
  }, [mode, sources, freshness, limitNum, limitError, targetNum, targetError, language, keywords, negative, d, account.daily_target]);

  const dirty = Object.keys(changes).length > 0;

  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
  const invalid = Boolean(limitError || targetError || sourcesError);
  const freshnessOptions = FRESHNESS.some((f) => f.value === freshness)
    ? FRESHNESS
    : [...FRESHNESS, { value: freshness, label: `${freshness} days` }].sort((a, b) => a.value - b.value);

  const save = (e: FormEvent) => {
    e.preventDefault();
    if (!dirty || invalid) return;
    update.mutate(changes, {
      onSuccess: (a) => toast("ok", "Discovery settings saved", `${a.name} · config v${a.config_version}`),
      onError: (err) => toast("error", "Settings were not saved", errorMessage(err)),
    });
  };

  return (
    <form onSubmit={save} className="reveal" aria-label="Discovery settings">
      {account.overrides.length > 0 && (
        <div className="form-section" style={{ paddingBottom: 0 }}>
          <Callout icon={<Info />}>
            A temporary request is active right now. These are the settings {account.name} returns to when it ends.
          </Callout>
        </div>
      )}
      <div className="form-section">
        <div className="form-section__head">
          <h3 className="form-section__title">Source types</h3>
          {sourcesError ? <span className="field__error">{sourcesError}</span> : <span className="faint" style={{ fontSize: "var(--fs-xs)" }}>{sources.length} selected</span>}
        </div>
        <div className="check-grid">
          {SOURCE_CHOICES.map((s) => (
            <label key={s} className="check">
              <input
                type="checkbox"
                checked={sources.includes(s)}
                onChange={(e) =>
                  setSources((cur) => (e.target.checked ? SOURCE_CHOICES.filter((x) => x === s || cur.includes(x)) : cur.filter((x) => x !== s)))
                }
              />
              {SOURCE_LABEL[s]}
            </label>
          ))}
        </div>
      </div>

      <div className="form-section">
        <div className="grid grid-2">
          <Field label="Freshness" hint="Only sources published within this window">
            <Segmented name="freshness" label="Freshness" value={freshness} options={freshnessOptions} onChange={setFreshness} />
          </Field>
          <Field label="Language" htmlFor="disc-lang">
            <select id="disc-lang" className="select" value={language} onChange={(e) => setLanguage(e.target.value)}>
              {Object.entries(LANGUAGE_LABEL).map(([code, name]) => (
                <option key={code} value={code}>
                  {name}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Candidate limit" htmlFor="disc-limit" error={limitError} hint="Sources to consider per run">
            <input id="disc-limit" name="candidate_limit" autoComplete="off" className="input input--mono" inputMode="numeric" value={limit} onChange={(e) => setLimit(e.target.value)} />
          </Field>
          <Field label="Create" htmlFor="disc-target" error={targetError} hint="Shorts per day for this account">
            <div className="row">
              <input id="disc-target" name="daily_target" autoComplete="off" className="input input--mono" style={{ width: 90 }} inputMode="numeric" value={target} onChange={(e) => setTarget(e.target.value)} />
              <span className="muted">Shorts</span>
            </div>
          </Field>
        </div>
      </div>

      <details className="form-section">
        <summary className="form-section__title" style={{ cursor: "pointer" }}>
          Keywords <span className="faint" style={{ fontWeight: 400 }}>— optional</span>
        </summary>
        <div className="grid grid-2" style={{ marginTop: "var(--s-3)" }}>
          <Field label="Prefer" htmlFor="disc-kw" hint="Comma-separated. Nudges ranking, never required.">
            <input id="disc-kw" name="keywords" autoComplete="off" spellCheck={false} className="input" value={keywords} onChange={(e) => setKeywords(e.target.value)} placeholder="speedrun, boss fight…" />
          </Field>
          <Field label="Avoid" htmlFor="disc-neg" hint="Comma-separated. Sources matching these are skipped.">
            <input id="disc-neg" name="negative_keywords" autoComplete="off" spellCheck={false} className="input" value={negative} onChange={(e) => setNegative(e.target.value)} placeholder="reupload, compilation…" />
          </Field>
        </div>
      </details>

      <div className="sticky-actions">
        <div className="btn-row">
          <DisabledRun icon={<Search />} label="Search now" />
          <DisabledRun icon={<FlaskConical />} label="Dry run" />
          <DisabledRun icon={<Rocket />} label="Start autopilot" />
        </div>
        <div className="btn-row">
          {dirty && <span className="faint" style={{ fontSize: "var(--fs-xs)" }}>Unsaved changes</span>}
          <Button type="submit" variant="primary" icon={<Save />} disabled={!dirty || invalid || update.isPending}>
            {update.isPending ? "Saving…" : "Save settings"}
          </Button>
        </div>
      </div>
    </form>
  );
}

/* ---------------- temporary: SPECIFIC TOPIC ---------------- */

function TopicForm({ account }: { account: Account }) {
  const setTopic = useSetTopic(account.slug);
  const toast = useToast();
  const [topic, setTopicText] = useState(account.discovery.optional_topic ?? "");
  const [scope, setScope] = useState<OverrideScope>("THIS_RUN_ONLY");
  const [negative, setNegative] = useState("");
  const [filterSources, setFilterSources] = useState(false);
  const [sources, setSources] = useState<SourceType[]>(account.discovery.source_types);
  const fallback = MODE_LABEL[account.discovery.base_mode];

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!topic.trim()) return;
    setTopic.mutate(
      {
        topic: topic.trim(),
        scope,
        negative_keywords: splitWords(negative),
        source_types: filterSources && sources.length ? sources : undefined,
      },
      {
        onSuccess: () => toast("ok", `Topic set: ${topic.trim()}`, `${SCOPE_LABEL[scope]}, then back to ${fallback.toLowerCase()}.`),
        onError: (err) => toast("error", "Topic was not set", errorMessage(err)),
      },
    );
  };

  return (
    <form onSubmit={submit} className="reveal" aria-label="Specific topic">
      <div className="form-section">
        <Field label="Topic" htmlFor="topic" hint="A game, dish, creator or event. Nothing permanent is created.">
          <input id="topic" name="topic" spellCheck={false} className="input" value={topic} onChange={(e) => setTopicText(e.target.value)} placeholder="GTA 6…" maxLength={120} autoComplete="off" />
        </Field>
        <Field label="For how long">
          <Segmented name="scope" label="Duration" value={scope} options={SCOPES.map((s) => ({ value: s, label: SCOPE_LABEL[s] }))} onChange={setScope} />
        </Field>
        <Callout icon={<Info />}>
          When it ends, {account.name} returns to <strong>{fallback}</strong> on its own. No category or campaign is needed.
        </Callout>
      </div>

      <div className="form-section">
        <h3 className="form-section__title">Optional</h3>
        <label className="check">
          <input type="checkbox" className="switch" disabled />
          <span>
            AI-generated search queries
            <span className="check__hint" style={{ display: "block" }}>Arrives with the query generator in Phase 5.</span>
          </span>
        </label>
        <Field label="Negative keywords" htmlFor="topic-neg" hint="Comma-separated, added to the account's own list">
          <input id="topic-neg" name="topic_negative_keywords" autoComplete="off" spellCheck={false} className="input" value={negative} onChange={(e) => setNegative(e.target.value)} placeholder="trailer reupload, leak…" />
        </Field>
        <label className="check">
          <input type="checkbox" className="switch" checked={filterSources} onChange={(e) => setFilterSources(e.target.checked)} />
          Limit source types for this topic
        </label>
        {filterSources && (
          <div className="check-grid reveal">
            {SOURCE_CHOICES.map((s) => (
              <label key={s} className="check">
                <input
                  type="checkbox"
                  checked={sources.includes(s)}
                  onChange={(e) => setSources((cur) => (e.target.checked ? [...cur, s] : cur.filter((x) => x !== s)))}
                />
                {SOURCE_LABEL[s]}
              </label>
            ))}
          </div>
        )}
      </div>

      <div className="sticky-actions">
        <div className="btn-row">
          <DisabledRun icon={<Search />} label="Search now" />
          <DisabledRun icon={<FlaskConical />} label="Dry run" />
        </div>
        <Button type="submit" variant="primary" icon={<Compass />} disabled={!topic.trim() || setTopic.isPending}>
          {setTopic.isPending ? "Setting…" : "Set topic"}
        </Button>
      </div>
    </form>
  );
}

/* ---------------- one-time: MANUAL SEARCH ---------------- */

function ManualSearchForm({ account }: { account: Account }) {
  const manual = useManualSearch(account.slug);
  const toast = useToast();
  const [text, setText] = useState("");
  const remaining = 1000 - text.length;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!text.trim()) return;
    manual.mutate(text.trim(), {
      onSuccess: () => {
        toast("ok", "Request saved for the next run", "It runs once, then the account returns to its usual mode.");
        setText("");
      },
      onError: (err) => toast("error", "Request was not saved", errorMessage(err)),
    });
  };

  return (
    <form onSubmit={submit} className="reveal" aria-label="Manual search">
      <div className="form-section">
        <Field
          label="What do you want the factory to find?"
          htmlFor="manual"
          hint={remaining < 200 ? `${remaining} characters left` : "Plain language. Stored as text and turned into search queries; never run as a command."}
        >
          <textarea
            id="manual"
            name="instruction"
            className="textarea"
            rows={5}
            maxLength={1000}
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Find recent GTA 6 completed streams with funny moments, strong reactions and unusual gameplay."
          />
        </Field>
        <div className="chip-list">
          {[
            "Completed streams from the last 3 days with big reactions",
            "Cooking fails with a clear payoff",
          ].map((example) => (
            <button key={example} type="button" className="chip" onClick={() => setText(example)} style={{ cursor: "pointer" }}>
              <Wand2 /> {example}
            </button>
          ))}
        </div>
      </div>
      <div className="sticky-actions">
        <div className="btn-row">
          <DisabledRun icon={<Search />} label="Search" />
          <DisabledRun icon={<FlaskConical />} label="Dry run" />
        </div>
        <Button type="submit" variant="primary" icon={<Save />} disabled={!text.trim() || manual.isPending}>
          {manual.isPending ? "Saving…" : "Save for next run"}
        </Button>
      </div>
    </form>
  );
}

/* ---------------- side panel: what is active ---------------- */

function ActivePanel({ account }: { account: Account }) {
  const disable = useDisableOverride(account.slug);
  const toast = useToast();
  const d = account.discovery;
  const override = account.overrides[0];

  return (
    <div className="stack">
      <Card title="Active now" icon={<Sparkles />} meta={`config v${account.config_version}`}>
        <div className="stack">
          <div>
            <span className="eyebrow">Effective mode</span>
            <div className="row" style={{ marginTop: 4 }}>
              <span style={{ fontWeight: 600, fontSize: "var(--fs-lg)" }}>{MODE_LABEL[d.mode]}</span>
              {d.mode === "AUTO_DISCOVERY" && <Badge tone="accent">Default</Badge>}
            </div>
          </div>
          {account.overrides.length === 0 ? (
            <p className="faint" style={{ fontSize: "var(--fs-sm)" }}>
              No temporary topic or request. {account.name} runs on its own settings.
            </p>
          ) : (
            account.overrides.map((o) => (
              <div key={o.id} className="callout" style={{ flexDirection: "column", gap: 8 }}>
                <div className="row-between" style={{ width: "100%" }}>
                  <span style={{ color: "var(--text)", fontWeight: 600 }} className="truncate">
                    {o.topic ?? "One-time request"}
                  </span>
                  <Badge tone="info" dot={false}>
                    {SCOPE_LABEL[o.scope]}
                  </Badge>
                </div>
                {o.instruction && <p style={{ fontSize: "var(--fs-xs)" }}>“{o.instruction}”</p>}
                <div className="row-between" style={{ width: "100%" }}>
                  <span className="faint row" style={{ fontSize: "var(--fs-xs)", gap: 4 }}>
                    <Clock size={12} />
                    {o.expires_at ? until(o.expires_at) : o.scope === "THIS_RUN_ONLY" ? "Ends after the next run" : "Until you end it"}
                  </span>
                  <ConfirmButton
                    icon={<CircleStop />}
                    prompt="End it now?"
                    confirmLabel="End"
                    onConfirm={() =>
                      disable.mutate(o.id, {
                        onSuccess: (a) => toast("ok", "Temporary topic ended", `Back to ${MODE_LABEL[a.discovery.mode].toLowerCase()}.`),
                        onError: (err) => toast("error", "Could not end it", errorMessage(err)),
                      })
                    }
                  >
                    End now
                  </ConfirmButton>
                </div>
              </div>
            ))
          )}
          {override && (
            <p className="faint" style={{ fontSize: "var(--fs-xs)" }}>
              Falls back to <strong style={{ color: "var(--text-2)" }}>{MODE_LABEL[d.base_mode]}</strong> when it ends.
            </p>
          )}
        </div>
      </Card>

      <Card title="Each run" icon={<Compass />}>
        <div className="funnel" aria-label="What one discovery run does">
          <div className="funnel__stage">
            <div className="funnel__num">{d.candidate_limit}</div>
            <div className="faint" style={{ fontSize: "var(--fs-xs)" }}>candidates, last {d.freshness_days}d</div>
          </div>
          <div className="funnel__stage">
            <div className="funnel__num">{account.daily_target}</div>
            <div className="faint" style={{ fontSize: "var(--fs-xs)" }}>Shorts per day</div>
          </div>
        </div>
        <p className="summary-line" style={{ marginTop: 12 }}>
          sources <b>{d.source_types.length}</b> · lang <b>{d.languages.join(", ")}</b> · ranking <b>{d.ranking_profile}</b>
        </p>
      </Card>
    </div>
  );
}

/* ---------------- page ---------------- */

export function Discovery() {
  const [params, setParams] = useSearchParams();
  const { accounts, account: current, setSlug } = useCurrentAccount();
  const requested = params.get("account");

  useEffect(() => {
    if (requested && accounts.some((a) => a.slug === requested)) setSlug(requested);
  }, [requested, accounts, setSlug]);

  const account = current;
  const [mode, setMode] = useState<DiscoveryMode | null>(null);

  useEffect(() => {
    if (account) setMode(currentMode(account));
    // Re-sync only when switching account, not on every refetch.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [account?.slug]);

  if (!account || !mode) {
    return (
      <>
        <PageHeader title="Discovery" description="Where the factory looks for source videos." />
        {accounts.length === 0 ? <Card><SkeletonRows rows={6} /></Card> : <EmptyState title="Pick an account" />}
      </>
    );
  }

  const formKey = `${account.slug}-${account.config_version}`;

  return (
    <>
      <PageHeader
        eyebrow={`Account · ${account.name}`}
        title="Discovery"
        description="Where the factory looks for source videos. Auto discovery works without a topic; a specific topic is always optional."
        actions={
          <Segmented
            name="acct"
            label="Account"
            value={account.slug}
            options={accounts.map((a) => ({ value: a.slug, label: a.name }))}
            onChange={(slug) => {
              setSlug(slug);
              setParams({ account: slug }, { replace: true });
            }}
          />
        }
      />
      <div className="discovery-layout">
        <Card flush>
          <div className="form-section">
            <div className="form-section__head">
              <h2 className="form-section__title">Discovery mode</h2>
            </div>
            <div className="choice-grid" role="radiogroup" aria-label="Discovery mode">
              {(["AUTO_DISCOVERY", "SPECIFIC_TOPIC", "TREND_WATCH", "MANUAL_SEARCH"] as DiscoveryMode[]).map((m) => (
                <label key={m} className="choice">
                  <input type="radio" name="mode" value={m} checked={mode === m} onChange={() => setMode(m)} />
                  <span className="choice__title">
                    {MODE_LABEL[m]}
                    {m === "AUTO_DISCOVERY" && <Badge tone="accent" dot={false}>Default</Badge>}
                  </span>
                  <span className="choice__text">{MODE_TEXT[m]}</span>
                </label>
              ))}
            </div>
          </div>
          {(mode === "AUTO_DISCOVERY" || mode === "TREND_WATCH") && (
            <PersistentSettings key={`${formKey}-${mode}`} account={account} mode={mode} />
          )}
          {mode === "SPECIFIC_TOPIC" && <TopicForm key={formKey} account={account} />}
          {mode === "MANUAL_SEARCH" && <ManualSearchForm key={account.slug} account={account} />}
        </Card>
        <ActivePanel account={account} />
      </div>
    </>
  );
}
