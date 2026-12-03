import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError, errorMessage } from "../api/client";
import { PageHeader } from "../components/PageHeader";
import { Button, ButtonLink, Card, Field } from "../components/primitives";
import { ErrorState } from "../components/states";
import { useI18n } from "../i18n";
import { accountPath, useCurrentAccount } from "../layout/AccountContext";
import { socialCopy } from "./socialCopy";
import "./socialHub.css";

interface Provider { platform: string; required_scopes: string[]; live_gate: string; external_id_example: string;
  mock_quota?: { limit: number; used: number; remaining: number; resets_at: string; live_remaining: null } }
interface Destination { id: string; platform: string; label: string; external_id: string; auth_state: string; scopes: string[]; version: number }
interface Master { item_id: string; edit_id: string; decision_id: string; artifact_id: string; sha256: string; rights_version: number; label: string; duration_us: number }
interface Attempt { id: string; platform: string; connection_id: string; external_id: string; item_id: string; text: string;
  scheduled_at: string; state: string; error?: string | null; post_id: string | null; events: { kind: string; at: string }[]; cost_usd: string; mode: "MOCK" }
interface Hub { mode: "MOCK"; timezone: string; providers: Provider[]; connections: Destination[]; masters: Master[]; jobs: Attempt[];
  existing: { platform: string; external_id: string | null; job_id: string | null; state: string; post_id: string | null;
    mode: "OPERATOR" | "FIXTURE"; provenance: string }[] }

function useSocialText() { return socialCopy[useI18n().lang]; }
function stateLabel(copy: ReturnType<typeof useSocialText>, state: string) {
  return Object.hasOwn(copy.states, state) ? copy.states[state as keyof typeof copy.states] : state;
}

export function SocialAccountPicker() {
  const x = useSocialText();
  const { accounts, target } = useCurrentAccount();
  const [picked, setPicked] = useState("");
  const slug = accounts.some(a => a.slug === picked) ? picked : (target ?? "");
  return <Card title={x.hub}><div className="social-controls">
    <Field htmlFor="social-account" label={x.account}><select className="input" id="social-account" value={slug}
      onChange={e => setPicked(e.target.value)}>
      {!slug && <option value="">{x.selectAccount}</option>}
      {accounts.map(a => <option key={a.slug} value={a.slug}>{a.name}</option>)}
    </select></Field>
    {slug && <ButtonLink to={accountPath(slug, "social")}>{x.open}</ButtonLink>}
  </div></Card>;
}

function Calendar({ hub, slug, submit, busy }: { hub: Hub; slug: string; submit: Submit; busy: boolean }) {
  const x = useSocialText();
  const { locale } = useI18n();
  const day = new Intl.DateTimeFormat(locale, { timeZone: hub.timezone, dateStyle: "long" });
  const hour = new Intl.DateTimeFormat(locale, { timeZone: hub.timezone, timeStyle: "short" });
  const grouped = new Map<string, Attempt[]>();
  for (const job of [...hub.jobs].sort((a, b) => Date.parse(a.scheduled_at) - Date.parse(b.scheduled_at))) {
    const date = day.format(new Date(job.scheduled_at));
    grouped.set(date, [...(grouped.get(date) ?? []), job]);
  }
  return <Card title={x.calendar} actions={<ButtonLink size="sm" to={"/queue?account=" + encodeURIComponent(slug)}>{x.queue}</ButtonLink>}>
    <div className="stack"><p>{x.calendarZone} <strong>{hub.timezone}</strong></p>
      {grouped.size === 0 && <p>{x.emptyCalendar}</p>}
      {Array.from(grouped, ([date, jobs]) => <section key={date}><h3>{date}</h3><ul className="social-list">
        {jobs.map(job => {
          const waiting = ["SCHEDULED", "QUEUED", "WAITING_RESOURCE"].includes(job.state);
          const unknown = ["PUBLISH_STATUS_UNKNOWN", "OUTCOME_UNKNOWN", "UNKNOWN"].includes(job.state);
          const success = ["COMPLETED", "CONFIRMED"].includes(job.state);
          const failed = ["FAILED", "REFUSED", "DEAD_LETTER"].includes(job.state);
          const endpoint = "/jobs/" + encodeURIComponent(job.id);
          const dest = hub.connections.find(c => c.id === job.connection_id);
          return <li key={job.id}><div className="row wrap">
            <time dateTime={job.scheduled_at}>{hour.format(new Date(job.scheduled_at))}</time>
            <strong>{job.platform} · {dest?.label ?? job.external_id}</strong><span>{stateLabel(x, job.state)}</span></div>
            <p className="social-text">{job.text}</p>
            {unknown && <p>{x.reason}</p>}
            {failed && <p>{job.error && Object.hasOwn(x.errors, job.error)
              ? x.errors[job.error as keyof typeof x.errors]
              : job.events.some(e => e.kind === "REFUSED") ? x.refused : x.stopped}</p>}
            {success && job.mode === "MOCK" && job.post_id?.startsWith("mock:" + job.platform + ":")
              ? <p>{x.receipt} <code>{job.post_id}</code></p> : <p>{x.receiptMissing}</p>}
            <p>{x.quota} <span>${job.cost_usd}</span></p>
            {job.events.length > 0 && <details><summary>{x.history}</summary><ol>{job.events.map((e, i) =>
              <li key={i}><time dateTime={e.at}>{hour.format(new Date(e.at))}</time> · <code>{e.kind}</code></li>)}</ol></details>}
            <div className="btn-row">
              {waiting && <Button size="sm" disabled={busy || Date.parse(job.scheduled_at) > Date.now()}
                onClick={() => submit({ method: "POST", path: endpoint + "/simulate", body: {}, notice: x.refreshed })}>{x.simulate}</Button>}
              {(waiting || ["RUNNING", "SUBMITTING", "LEASED"].includes(job.state)) && <Button size="sm" disabled={busy}
                onClick={() => submit({ method: "POST", path: endpoint + "/cancel", body: {}, notice: x.refreshed })}>{x.cancel}</Button>}
            </div>
          </li>;
        })}
      </ul></section>)}
    </div>
  </Card>;
}

function AccountHub({ slug }: { slug: string }) {
  const x = useSocialText();
  const { account } = useCurrentAccount();
  const client = useQueryClient();
  const key = ["social", slug];
  const base = "/api/accounts/" + encodeURIComponent(slug) + "/social";
  const query = useQuery({ queryKey: key, retry: false, refetchInterval: 15_000,
    queryFn: ({ signal }) => api<Hub>(base, "GET", undefined, { signal }) });
  const busy = useRef(false);
  const [notice, setNotice] = useState("");
  const mutation = useMutation({
    retry: false,
    mutationFn: (op: Change) => api(base + op.path, op.method, op.body),
    onSuccess: (_, op) => setNotice(op.notice),
    onSettled: async () => {
      try { await client.invalidateQueries({ queryKey: key, exact: true }); }
      finally { busy.current = false; }
    },
  });
  const submit: Submit = op => {
    if (busy.current || !query.data || query.isError || query.data.mode !== "MOCK") return;
    busy.current = true;
    setNotice("");
    mutation.mutate(op);
  };
  const hub = query.data;
  const code = mutation.error instanceof ApiError ? mutation.error.code : null;
  return <div className="social-hub stack">
    <PageHeader title={x.hub} eyebrow={account?.name} description={x.description}
      actions={<Button onClick={() => void query.refetch()} disabled={query.isFetching}>{x.reload}</Button>} />
    <p className="social-scope"><strong>{x.local}</strong> · {x.scope}</p>
    {query.isError && <ErrorState error={query.error} onRetry={() => void query.refetch()} />}
    {query.isPending && <p role="status">{x.busy}</p>}
    {mutation.isError && <p role="alert">{x.failed} {code && Object.hasOwn(x.errors, code)
      ? x.errors[code as keyof typeof x.errors] : errorMessage(mutation.error)}</p>}
    <div role="status" aria-atomic="true">{mutation.isPending ? x.busy : notice}</div>
    {hub?.mode === "MOCK" && !query.isError && <>
      <div className="social-grid"><Destinations hub={hub} submit={submit} busy={mutation.isPending} />
        <Composer hub={hub} slug={slug} submit={submit} busy={mutation.isPending} /></div>
      <Calendar hub={hub} slug={slug} submit={submit} busy={mutation.isPending} />
      <Card title={x.existing}>{hub.existing.length === 0 ? <p>{x.noOperator}</p> :
        <ul className="social-list">{hub.existing.map((row, i) => <li key={row.job_id ?? i}>
          <strong>{row.platform}</strong> · {row.external_id ?? "—"} · {stateLabel(x, row.state)}
          <p>{row.mode === "FIXTURE" ? x.provenance.FIXTURE
            : x.provenance[row.provenance as keyof typeof x.provenance] ?? x.provenance.LOCAL_RECORD}</p>
          {row.post_id && <p>{x.externalReceipt} <code>{row.post_id}</code></p>}
          {!row.post_id && <p>{x.receiptMissing}</p>}
        </li>)}</ul>}
      </Card>
    </>}
  </div>;
}

export function SocialHub() {
  const { slug } = useCurrentAccount();
  return slug ? <AccountHub key={slug} slug={slug} /> : null;
}

type Change = { method: "POST" | "PUT"; path: string; body: unknown; notice: string };
type Submit = (op: Change) => void;

function Destinations({ hub, submit, busy }: { hub: Hub; submit: Submit; busy: boolean }) {
  const x = useSocialText();
  const [picked, setPicked] = useState("");
  const [identifier, setIdentifier] = useState("");
  const [name, setName] = useState("");
  const provider = hub.providers.find(p => p.platform === picked) ?? hub.providers[0];
  return <Card title={x.connections}><div className="stack">
    {provider && <form className="stack" onSubmit={event => {
      event.preventDefault();
      submit({ method: "PUT", path: "/connections", body: { platform: provider.platform,
        external_id: identifier.trim(), label: name.trim(), scopes: provider.required_scopes }, notice: x.saved });
    }}>
      <Field htmlFor="social-platform" label={x.platform}><select className="input" id="social-platform" value={provider.platform}
        onChange={e => { setPicked(e.target.value); setIdentifier(""); setName(""); }}>
        {hub.providers.map(p => <option key={p.platform}>{p.platform}</option>)}
      </select></Field>
      <div className="social-controls">
        <Field htmlFor="social-external-id" label={x.external}><input className="input" id="social-external-id" value={identifier}
          required maxLength={220} placeholder={provider.external_id_example} onChange={e => setIdentifier(e.target.value)} /></Field>
        <Field htmlFor="social-label" label={x.name}><input className="input" id="social-label" value={name}
          required maxLength={100} onChange={e => setName(e.target.value)} /></Field>
      </div>
      <p>{x.scopes} <code>{provider.required_scopes.join(", ")}</code></p>
      <small>{x.live} {x.gates[provider.platform as keyof typeof x.gates] ?? provider.live_gate}</small>
      <small>{x.cost} · {x.liveQuota}</small>
      {provider.mock_quota && <small>{x.mockQuota} <strong>{provider.mock_quota.remaining} / {provider.mock_quota.limit}</strong>
        {" · "}{x.used} {provider.mock_quota.used} · {x.resets} <time dateTime={provider.mock_quota.resets_at}>
          {provider.mock_quota.resets_at.slice(0, 10)} UTC</time></small>}
      <div><Button disabled={busy || !name.trim() || !identifier.trim()} type="submit">{x.grant}</Button></div>
    </form>}
    {hub.connections.length === 0 ? <p>{x.none}</p> : <ul className="social-list">
      {hub.connections.map(c => <li key={c.id}><strong>{c.label}</strong> · {c.platform} · <code>{c.external_id}</code>
        <p>{c.auth_state === "MOCK_GRANTED" ? x.active : x.revoked}</p>
        {c.scopes.length > 0 && <small>{x.scopes} <code>{c.scopes.join(", ")}</code></small>}
        <div>{c.auth_state === "MOCK_GRANTED" ? <Button size="sm" disabled={busy} onClick={() => submit({ method: "POST",
          path: "/connections/" + encodeURIComponent(c.id) + "/revoke", body: { expected_version: c.version }, notice: x.withdrawn })}>{x.revoke}</Button>
          : <Button size="sm" disabled={busy} onClick={() => submit({ method: "PUT", path: "/connections", body: {
            platform: c.platform, external_id: c.external_id, label: c.label, expected_version: c.version,
            scopes: hub.providers.find(p => p.platform === c.platform)?.required_scopes ?? [],
          }, notice: x.saved })}>{x.grant}</Button>}</div>
      </li>)}
    </ul>}
  </div></Card>;
}

function Composer({ hub, slug, submit, busy }: { hub: Hub; slug: string; submit: Submit; busy: boolean }) {
  const x = useSocialText();
  const [original, setOriginal] = useState<Master | null>(null);
  const [targets, setTargets] = useState<Record<string, {text: string; version: number}>>({});
  const [when, setWhen] = useState({ wallTime: "", zone: hub.timezone });
  const replay = useRef<{ body: string; id: string } | null>(null);
  const selected = original && hub.masters.find(m => m.item_id === original.item_id && m.edit_id === original.edit_id
    && m.artifact_id === original.artifact_id && m.decision_id === original.decision_id
    && m.sha256 === original.sha256 && m.rights_version === original.rights_version);
  const permitted = hub.connections.filter(c => c.auth_state === "MOCK_GRANTED");
  const destinations = permitted.flatMap(c => {
    const draft = targets[c.id];
    return draft && draft.version === c.version ? [{ connection_id: c.id, version: c.version, text: draft.text }] : [];
  });
  const staleTargets = Object.keys(targets).filter(id => !destinations.some(d => d.connection_id === id));
  const ready = !!selected && !!when.wallTime && when.zone === hub.timezone && !staleTargets.length
    && destinations.length > 0 && destinations.every(c => c.text.trim());
  function schedule() {
    if (!ready || !selected) return;
    const { item_id, edit_id, artifact_id, decision_id, sha256, rights_version } = selected;
    const body = { master: { item_id, edit_id, artifact_id, decision_id, sha256, rights_version }, timezone: when.zone,
      local_time: when.wallTime, targets: destinations };
    const value = JSON.stringify(body);
    if (replay.current?.body !== value) replay.current = { body: value, id: crypto.randomUUID() };
    submit({ method: "POST", path: "/plans", body: { ...body, request_id: replay.current.id }, notice: x.scheduled });
  }
  return <Card title={x.compose}><form className="stack" onSubmit={e => { e.preventDefault(); schedule(); }}>
    <Field label={x.master} htmlFor="social-master"><select id="social-master" className="input" value={selected?.artifact_id ?? ""}
      onChange={e => setOriginal(hub.masters.find(m => m.artifact_id === e.target.value) ?? null)}>
      <option value="">{x.choose}</option>
      {hub.masters.map(m => <option key={m.artifact_id} value={m.artifact_id}>{m.label} · {m.artifact_id.slice(-8)}</option>)}
    </select></Field>
    {hub.masters.length === 0 && <p>{x.noMaster} <Link to={accountPath(slug, "review")}>{x.review}</Link></p>}
    {original && !selected && <p role="alert">{x.masterChanged}</p>}
    {selected && <div className="social-proof"><span>{x.duration} {(selected.duration_us / 1_000_000).toLocaleString()} s</span>
      <div>{x.hash} <code>{selected.sha256}</code></div></div>}
    {destinations.length === 0 && <p>{x.chooseTarget}</p>}
    {staleTargets.map(id => <div key={id} className="stack-sm"><p role="alert">{x.targetChanged}</p>
      <p>{hub.connections.find(c => c.id === id)?.label ?? id} · {targets[id]?.text}</p>
      <Button size="sm" type="button" onClick={() => {
        const copy = { ...targets }; delete copy[id]; setTargets(copy);
      }}>{x.removeTarget}</Button></div>)}
    {permitted.map(c => {
      const draft = targets[c.id];
      const picked = draft?.version === c.version;
      return <div className="stack-sm" key={c.id}>
        <label><input type="checkbox" checked={picked} onChange={e => {
          const changes = { ...targets };
          if (e.target.checked) changes[c.id] = { text: draft?.text ?? "", version: c.version };
          else delete changes[c.id];
          setTargets(changes);
        }} /> {c.platform} · {c.label}</label>
        {picked && <Field label={x.caption + " · " + c.label} htmlFor={"caption-" + c.id}>
          <textarea className="input" id={"caption-" + c.id} rows={3} maxLength={120} required value={draft?.text ?? ""}
            onChange={e => setTargets({ ...targets, [c.id]: { text: e.target.value, version: c.version } })} />
        </Field>}
      </div>;
    })}
    <Field label={x.when + " · " + hub.timezone} htmlFor="social-time"><input id="social-time" className="input"
      type="datetime-local" value={when.zone === hub.timezone ? when.wallTime : ""} required aria-describedby="social-time-hint"
      onChange={e => setWhen({ wallTime: e.target.value, zone: hub.timezone })} /></Field>
    <small id="social-time-hint">{x.timeHint} <code>{hub.timezone}</code></small>
    <div><Button type="submit" variant="primary" disabled={busy || !ready}>{x.plan}</Button></div>
  </form></Card>;
}
