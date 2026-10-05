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
import { useI18n } from "../i18n";
import { useCurrentAccount } from "../layout/AccountContext";
import { CONTENT_LANGUAGE, splitWords, useFmt } from "../lib/format";

const SOURCE_CHOICES: SourceType[] = ["STANDARD_VIDEO", "LONG_FORM_VIDEO", "STREAM_VOD", "LIVE_STREAM", "SHORT"];
const FRESHNESS = [1, 3, 7, 30] as const;
const SCOPES: OverrideScope[] = ["THIS_RUN_ONLY", "HOURS_24", "DAYS_7", "UNTIL_DISABLED"];
const MODES: DiscoveryMode[] = ["AUTO_DISCOVERY", "SPECIFIC_TOPIC", "TREND_WATCH", "MANUAL_SEARCH"];

function sameList(a: readonly string[], b: readonly string[]): boolean {
  return a.length === b.length && a.every((x, i) => x === b[i]);
}

/** Phase 5 actions: visible, disabled, and saying why. */
function DisabledRun({ icon, label }: { icon: ReactNode; label: string }) {
  const { t } = useI18n();
  return (
    <Tooltip content={t.discovery.phase5}>
      <Button icon={icon} disabled aria-disabled>
        {label}
      </Button>
    </Tooltip>
  );
}

function SourceChecks({ value, onChange }: { value: SourceType[]; onChange: (next: SourceType[]) => void }) {
  const { t } = useI18n();
  return (
    <div className="check-grid">
      {SOURCE_CHOICES.map((s) => (
        <label key={s} className="check">
          <input
            type="checkbox"
            checked={value.includes(s)}
            onChange={(e) => onChange(e.target.checked ? SOURCE_CHOICES.filter((x) => x === s || value.includes(x)) : value.filter((x) => x !== s))}
          />
          {t.enums.source[s]}
        </label>
      ))}
    </div>
  );
}

/* ---------------- permanent settings: AUTO / TREND ---------------- */

function PersistentSettings({ account, mode }: { account: Account; mode: "AUTO_DISCOVERY" | "TREND_WATCH" }) {
  const { t, f } = useI18n();
  const x = t.discovery;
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
  const limitError = !Number.isInteger(limitNum) || limitNum < 1 || limitNum > 500 ? f(x.between, { a: 1, b: 500 }) : null;
  const targetError = !Number.isInteger(targetNum) || targetNum < 0 || targetNum > 100 ? f(x.between, { a: 0, b: 100 }) : null;
  const sourcesError = sources.length === 0 ? x.pickOne : null;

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
  const invalid = Boolean(limitError || targetError || sourcesError);

  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const label = (days: number) =>
    days === 1 ? x.freshnessOpt.d1 : days === 3 ? x.freshnessOpt.d3 : days === 7 ? x.freshnessOpt.d7 : days === 30 ? x.freshnessOpt.d30 : f(x.freshnessOpt.dn, { n: days });
  const values: number[] = FRESHNESS.includes(freshness as (typeof FRESHNESS)[number]) ? [...FRESHNESS] : [...FRESHNESS, freshness].sort((a, b) => a - b);
  const languages = CONTENT_LANGUAGE[language] ? Object.keys(CONTENT_LANGUAGE) : [...Object.keys(CONTENT_LANGUAGE), language];

  const save = (e: FormEvent) => {
    e.preventDefault();
    if (!dirty || invalid) return;
    update.mutate(changes, {
      onSuccess: (a) => toast("ok", x.saved, f(x.savedDetail, { name: a.name, v: a.config_version })),
      onError: (err) => toast("error", x.notSaved, errorMessage(err)),
    });
  };

  return (
    <form onSubmit={save} className="reveal" aria-label={x.modeTitle}>
      {account.overrides.length > 0 && (
        <div className="form-section" style={{ paddingBottom: 0 }}>
          <Callout icon={<Info />}>{f(x.overrideActive, { name: account.name })}</Callout>
        </div>
      )}
      <div className="form-section">
        <div className="form-section__head">
          <h3 className="form-section__title">{x.sourceTypes}</h3>
          {sourcesError ? <span className="field__error">{sourcesError}</span> : <span className="faint" style={{ fontSize: "var(--fs-xs)" }}>{f(x.selected, { n: sources.length })}</span>}
        </div>
        <SourceChecks value={sources} onChange={setSources} />
      </div>

      <div className="form-section">
        <div className="grid grid-2">
          <Field label={x.freshness} hint={x.freshnessHint}>
            <Segmented name="freshness" label={x.freshness} value={freshness} options={values.map((v) => ({ value: v, label: label(v) }))} onChange={setFreshness} />
          </Field>
          <Field label={x.sourceLanguage} htmlFor="disc-lang" hint={x.sourceLanguageHint}>
            <select id="disc-lang" name="source_language" className="select" value={language} onChange={(e) => setLanguage(e.target.value)} translate="no">
              {languages.map((code) => (
                <option key={code} value={code}>
                  {CONTENT_LANGUAGE[code] ?? code}
                </option>
              ))}
            </select>
          </Field>
          <Field label={x.candidateLimit} htmlFor="disc-limit" error={limitError} hint={x.candidateHint}>
            <input id="disc-limit" name="candidate_limit" autoComplete="off" className="input input--mono" inputMode="numeric" value={limit} onChange={(e) => setLimit(e.target.value)} />
          </Field>
          <Field label={x.create} htmlFor="disc-target" error={targetError} hint={x.createHint}>
            <div className="row">
              <input id="disc-target" name="daily_target" autoComplete="off" className="input input--mono" style={{ width: 90 }} inputMode="numeric" value={target} onChange={(e) => setTarget(e.target.value)} />
              <span className="muted">{x.shorts}</span>
            </div>
          </Field>
        </div>
      </div>

      <details className="form-section">
        <summary className="form-section__title" style={{ cursor: "pointer" }}>
          {x.keywords} <span className="faint" style={{ fontWeight: 400 }}>{x.optional}</span>
        </summary>
        <div className="grid grid-2" style={{ marginTop: "var(--s-3)" }}>
          <Field label={x.prefer} htmlFor="disc-kw" hint={x.preferHint}>
            <input id="disc-kw" name="keywords" autoComplete="off" spellCheck={false} className="input" value={keywords} onChange={(e) => setKeywords(e.target.value)} placeholder={x.preferPlaceholder} />
          </Field>
          <Field label={x.avoid} htmlFor="disc-neg" hint={x.avoidHint}>
            <input id="disc-neg" name="negative_keywords" autoComplete="off" spellCheck={false} className="input" value={negative} onChange={(e) => setNegative(e.target.value)} placeholder={x.avoidPlaceholder} />
          </Field>
        </div>
      </details>

      <div className="sticky-actions">
        <div className="btn-row">
          <DisabledRun icon={<Search />} label={x.searchNow} />
          <DisabledRun icon={<FlaskConical />} label={x.dryRun} />
          <DisabledRun icon={<Rocket />} label={x.startAutopilot} />
        </div>
        <div className="btn-row">
          {dirty && <span className="faint" style={{ fontSize: "var(--fs-xs)" }}>{t.common.unsavedChanges}</span>}
          <Button type="submit" variant="primary" icon={<Save />} disabled={!dirty || invalid || update.isPending}>
            {update.isPending ? t.common.saving : x.saveSettings}
          </Button>
        </div>
      </div>
    </form>
  );
}

/* ---------------- temporary: SPECIFIC TOPIC ---------------- */

function TopicForm({ account }: { account: Account }) {
  const { t, f } = useI18n();
  const x = t.discovery;
  const setTopic = useSetTopic(account.slug);
  const toast = useToast();
  const [topic, setTopicText] = useState(account.discovery.optional_topic ?? "");
  const [scope, setScope] = useState<OverrideScope>("THIS_RUN_ONLY");
  const [negative, setNegative] = useState("");
  const [filterSources, setFilterSources] = useState(false);
  const [sources, setSources] = useState<SourceType[]>(account.discovery.source_types);
  const fallback = t.enums.mode[account.discovery.base_mode];

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!topic.trim()) return;
    setTopic.mutate(
      { topic: topic.trim(), scope, negative_keywords: splitWords(negative), source_types: filterSources && sources.length ? sources : undefined },
      {
        onSuccess: () => toast("ok", f(x.topicSet, { topic: topic.trim() }), f(x.topicSetDetail, { scope: t.enums.scope[scope], mode: fallback })),
        onError: (err) => toast("error", x.topicNotSet, errorMessage(err)),
      },
    );
  };

  return (
    <form onSubmit={submit} className="reveal" aria-label={t.enums.mode.SPECIFIC_TOPIC}>
      <div className="form-section">
        <Field label={x.topic} htmlFor="topic" hint={x.topicHint}>
          <input id="topic" name="topic" spellCheck={false} className="input" value={topic} onChange={(e) => setTopicText(e.target.value)} placeholder={x.topicPlaceholder} maxLength={120} autoComplete="off" />
        </Field>
        <Field label={x.howLong}>
          <Segmented name="scope" label={x.duration} value={scope} options={SCOPES.map((s) => ({ value: s, label: t.enums.scope[s] }))} onChange={setScope} />
        </Field>
        <Callout icon={<Info />}>{f(x.fallbackNote, { name: account.name, mode: fallback })}</Callout>
      </div>

      <div className="form-section">
        <h3 className="form-section__title">{x.optionalTitle}</h3>
        <label className="check">
          <input type="checkbox" className="switch" disabled />
          <span>
            {x.aiQueries}
            <span className="check__hint" style={{ display: "block" }}>{x.aiQueriesHint}</span>
          </span>
        </label>
        <Field label={x.negativeKeywords} htmlFor="topic-neg" hint={x.negativeHint}>
          <input id="topic-neg" name="topic_negative_keywords" autoComplete="off" spellCheck={false} className="input" value={negative} onChange={(e) => setNegative(e.target.value)} placeholder={x.negativePlaceholder} />
        </Field>
        <label className="check">
          <input type="checkbox" className="switch" checked={filterSources} onChange={(e) => setFilterSources(e.target.checked)} />
          {x.limitSources}
        </label>
        {filterSources && (
          <div className="reveal">
            <SourceChecks value={sources} onChange={setSources} />
          </div>
        )}
      </div>

      <div className="sticky-actions">
        <div className="btn-row">
          <DisabledRun icon={<Search />} label={x.searchNow} />
          <DisabledRun icon={<FlaskConical />} label={x.dryRun} />
        </div>
        <Button type="submit" variant="primary" icon={<Compass />} disabled={!topic.trim() || setTopic.isPending}>
          {setTopic.isPending ? x.setting : x.setTopic}
        </Button>
      </div>
    </form>
  );
}

/* ---------------- one-time: MANUAL SEARCH ---------------- */

function ManualSearchForm({ account }: { account: Account }) {
  const { t, f } = useI18n();
  const x = t.discovery;
  const manual = useManualSearch(account.slug);
  const toast = useToast();
  const [text, setText] = useState("");
  const remaining = 1000 - text.length;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!text.trim()) return;
    manual.mutate(text.trim(), {
      onSuccess: () => {
        toast("ok", x.requestSaved, x.requestSavedDetail);
        setText("");
      },
      onError: (err) => toast("error", x.requestNotSaved, errorMessage(err)),
    });
  };

  return (
    <form onSubmit={submit} className="reveal" aria-label={t.enums.mode.MANUAL_SEARCH}>
      <div className="form-section">
        <Field label={x.manualLabel} htmlFor="manual" hint={remaining < 200 ? f(x.charsLeft, { n: remaining }) : x.manualHint}>
          <textarea id="manual" name="instruction" className="textarea" rows={5} maxLength={1000} value={text} onChange={(e) => setText(e.target.value)} placeholder={x.manualPlaceholder} />
        </Field>
        <div className="chip-list">
          {x.examples.map((example) => (
            <button key={example} type="button" className="chip" onClick={() => setText(example)} style={{ cursor: "pointer" }}>
              <Wand2 /> {example}
            </button>
          ))}
        </div>
      </div>
      <div className="sticky-actions">
        <div className="btn-row">
          <DisabledRun icon={<Search />} label={x.search} />
          <DisabledRun icon={<FlaskConical />} label={x.dryRun} />
        </div>
        <Button type="submit" variant="primary" icon={<Save />} disabled={!text.trim() || manual.isPending}>
          {manual.isPending ? t.common.saving : x.saveForNextRun}
        </Button>
      </div>
    </form>
  );
}

/* ---------------- side panel: what is active ---------------- */

function ActivePanel({ account }: { account: Account }) {
  const { t, f, lang } = useI18n();
  const fmt = useFmt();
  const x = t.discovery;
  const disable = useDisableOverride(account.slug);
  const toast = useToast();
  const d = account.discovery;

  return (
    <div className="stack">
      <Card title={x.activeNow} icon={<Sparkles />} meta={f(x.configV, { v: account.config_version })}>
        <div className="stack">
          <div>
            <span className="eyebrow">{x.effectiveMode}</span>
            <div className="row wrap" style={{ marginTop: 4 }}>
              <span style={{ fontWeight: 600, fontSize: "var(--fs-lg)" }}>{t.enums.mode[d.mode]}</span>
              {d.mode === "AUTO_DISCOVERY" && <Badge tone="accent">{t.common.default}</Badge>}
            </div>
          </div>
          {account.overrides.length === 0 ? (
            <p className="faint" style={{ fontSize: "var(--fs-sm)" }}>{f(x.noOverride, { name: account.name })}</p>
          ) : (
            account.overrides.map((o) => (
              <div key={o.id} className="callout" style={{ flexDirection: "column", gap: 8 }}>
                <div className="row-between" style={{ width: "100%" }}>
                  <span style={{ color: "var(--text)", fontWeight: 600 }} className="truncate" title={o.topic ?? ""}>
                    {o.topic ?? x.oneTimeRequest}
                  </span>
                  <Badge tone="info" dot={false}>{t.enums.scope[o.scope]}</Badge>
                </div>
                {o.instruction && <p style={{ fontSize: "var(--fs-xs)" }}>{lang === "ru" ? `«${o.instruction}»` : `“${o.instruction}”`}</p>}
                <div className="row-between wrap" style={{ width: "100%" }}>
                  <span className="faint row" style={{ fontSize: "var(--fs-xs)", gap: 4 }}>
                    <Clock size={12} />
                    {o.expires_at ? fmt.until(o.expires_at) : o.scope === "THIS_RUN_ONLY" ? x.endsAfterRun : x.untilYouEnd}
                  </span>
                  <ConfirmButton
                    icon={<CircleStop />}
                    prompt={x.endPrompt}
                    confirmLabel={x.end}
                    onConfirm={() =>
                      disable.mutate(o.id, {
                        onSuccess: (a) => toast("ok", x.ended, f(x.endedDetail, { mode: t.enums.mode[a.discovery.mode] })),
                        onError: (err) => toast("error", x.endFailed, errorMessage(err)),
                      })
                    }
                  >
                    {x.endNow}
                  </ConfirmButton>
                </div>
              </div>
            ))
          )}
          {account.overrides.length > 0 && (
            <p className="faint" style={{ fontSize: "var(--fs-xs)" }}>{f(x.fallsBack, { mode: t.enums.mode[d.base_mode] })}</p>
          )}
        </div>
      </Card>

      <Card title={x.eachRun} icon={<Compass />}>
        <div className="funnel" aria-label={x.runFunnel}>
          <div className="funnel__stage">
            <div className="funnel__num">{d.candidate_limit}</div>
            <div className="faint" style={{ fontSize: "var(--fs-xs)" }}>{f(x.candidatesLastDays, { n: d.freshness_days })}</div>
          </div>
          <div className="funnel__stage">
            <div className="funnel__num">{account.daily_target}</div>
            <div className="faint" style={{ fontSize: "var(--fs-xs)" }}>{x.shortsPerDay}</div>
          </div>
        </div>
        <p className="summary-line" style={{ marginTop: 12 }}>
          {f(x.summary, { n: d.source_types.length, lang: d.languages.join(", "), rank: d.ranking_profile })}
        </p>
      </Card>
    </div>
  );
}

/* ---------------- page ---------------- */

export function Discovery() {
  const { t, f } = useI18n();
  const x = t.discovery;
  const [params, setParams] = useSearchParams();
  const { accounts, account, setSlug } = useCurrentAccount();
  const requested = params.get("account");

  useEffect(() => {
    if (requested && accounts.some((a) => a.slug === requested)) setSlug(requested);
  }, [requested, accounts, setSlug]);

  const [mode, setMode] = useState<DiscoveryMode | null>(null);

  useEffect(() => {
    if (account) setMode(account.discovery.mode);
    // Re-sync only when switching account, not on every refetch.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [account?.slug]);

  if (!account || !mode) {
    return (
      <>
        <PageHeader title={x.title} description={x.description} />
        {accounts.length === 0 ? <Card><SkeletonRows rows={6} /></Card> : <EmptyState title={x.pickAccount} />}
      </>
    );
  }

  const formKey = `${account.slug}-${account.config_version}`;

  return (
    <>
      <PageHeader
        eyebrow={f(x.eyebrow, { name: account.name })}
        title={x.title}
        description={x.description}
        actions={
          <Segmented
            name="acct"
            label={x.account}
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
              <h2 className="form-section__title">{x.modeTitle}</h2>
            </div>
            <div className="choice-grid" role="radiogroup" aria-label={x.modeTitle}>
              {MODES.map((m) => (
                <label key={m} className="choice">
                  <input type="radio" name="mode" value={m} checked={mode === m} onChange={() => setMode(m)} />
                  <span className="choice__title">
                    {t.enums.mode[m]}
                    {m === "AUTO_DISCOVERY" && <Badge tone="accent" dot={false}>{t.common.default}</Badge>}
                  </span>
                  <span className="choice__text">{t.enums.modeText[m]}</span>
                </label>
              ))}
            </div>
          </div>
          {(mode === "AUTO_DISCOVERY" || mode === "TREND_WATCH") && <PersistentSettings key={`${formKey}-${mode}`} account={account} mode={mode} />}
          {mode === "SPECIFIC_TOPIC" && <TopicForm key={formKey} account={account} />}
          {mode === "MANUAL_SEARCH" && <ManualSearchForm key={account.slug} account={account} />}
        </Card>
        <ActivePanel account={account} />
      </div>
    </>
  );
}
