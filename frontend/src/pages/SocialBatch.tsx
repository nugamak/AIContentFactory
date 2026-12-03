import { useEffect, useRef, useState } from "react";
import { useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api, ApiError } from "../api/client";
import { PageHeader } from "../components/PageHeader";
import { Button, ButtonLink, Card, Field } from "../components/primitives";
import { ErrorState } from "../components/states";
import { useCurrentAccount, accountPath } from "../layout/AccountContext";
import { Composer } from "./SocialHub";
import { useLocalCopy } from "./socialTools";
import { useI18n } from "../i18n";
import { socialCopy } from "./socialCopy";
import { socialPath, type Plan, type Hub } from "./socialTypes";
import { DailyBatch } from "./SocialDaily";
import "./socialHub.css";

type Staged = {slug:string; plan:Plan; labels:string[]; masterLabel:string};
type ApprovedPreview = {preview_sha256:string; entries:{slug:string;targets:number}[]};
type Scheduled = {entries:{slug:string; jobs:string[]}[]};

function AccountPlan({slug, stage, busy}:{slug:string;stage:(v:Staged)=>void;busy:boolean}) {
  const t=useLocalCopy();
  const q=useQuery({queryKey:["social",slug],retry:false,refetchInterval:15000,
    queryFn:({signal})=>api<Hub>(socialPath(slug),"GET",undefined,{signal})});
  if(q.isError) return <ErrorState error={q.error} onRetry={()=>void q.refetch()} />;
  if(!q.data || q.data.mode!=="MOCK") return <p role="status">{t("Загрузка аккаунта…","Loading account…")}</p>;
  const hub=q.data;
  return <Composer slug={slug} hub={hub} busy={busy} stage={plan=>stage({slug,plan,
    labels:plan.targets.map(target=>{const d=hub.connections.find(row=>row.id===target.connection_id);return d ? d.platform+" · "+d.label : target.connection_id;}),
    masterLabel:hub.masters.find(m=>m.artifact_id===plan.master.artifact_id)?.label ?? plan.master.artifact_id})} />;
}

export default function SocialBatch() {
  const t=useLocalCopy(), {accounts}=useCurrentAccount(), cache=useQueryClient();
  const [tab,setTab]=useState<"batch"|"calendar"|"daily">("batch");
  const [slug,setSlug]=useState("");
  const [drafts,setDrafts]=useState<Staged[]>([]), [preview,setPreview]=useState<ApprovedPreview|null>(null);
  const [result,setResult]=useState<Scheduled|null>(null), [error,setError]=useState("");
  const lock=useRef(false), [busy,setBusy]=useState(false);
  const picker=useRef<HTMLSelectElement>(null), receipt=useRef<HTMLDivElement>(null);
  useEffect(()=>{if(result)receipt.current?.focus();},[result]);
  const picked=accounts.some(row=>row.slug===slug && row.status==="ACTIVE") ? slug : "";
  const plans=drafts.map(({slug,plan})=>({slug,plan}));
  const expected=new Map(plans.map(row=>[row.slug,row.plan.targets.length]));
  const accepted=!!preview && /^[a-f0-9]{64}$/.test(preview.preview_sha256) &&
    preview.entries.length===expected.size && new Set(preview.entries.map(v=>v.slug)).size===expected.size &&
    preview.entries.every(r=>expected.get(r.slug)===r.targets);
  function changeDrafts(next:Staged[]) {
    setDrafts(next);setPreview(null);setResult(null);setError("");
  }
  async function submit(confirm:boolean) {
    if(lock.current || picked || !plans.length || (confirm && (!accepted || result))) return;
    setError("");lock.current=true;setBusy(true);
    try {
      if(confirm && preview) {
        const response=await api<Scheduled>("/api/social/batches","POST",{entries:plans,preview_sha256:preview.preview_sha256});
        if(response.entries.length!==expected.size || new Set(response.entries.map(v=>v.slug)).size!==expected.size ||
          !response.entries.every(r=>r.jobs.length===expected.get(r.slug))) throw new Error("Unexpected batch receipt");
        setResult(response);
        await Promise.all(plans.map(p=>cache.invalidateQueries({queryKey:["social",p.slug],exact:true})));
      } else {
        setPreview(await api<ApprovedPreview>("/api/social/batches/preview","POST",{entries:plans}));
      }
    } catch (cause) {
      setPreview(null);
      setError(cause instanceof ApiError && cause.code==="SOCIAL_BATCH_PREVIEW_REQUIRED"
        ? t("Предварительная проверка отсутствует или устарела. Проверьте пакет ещё раз перед подтверждением.",
          "The batch preview is missing or expired. Preview the batch again before confirming.")
        : t("Пакет не подтверждён. Проверьте календарь и актуальность прав, времени и мастеров перед новой проверкой.",
        "Batch unconfirmed. Check the calendar, rights, time and approved masters before checking again."));
    } finally {lock.current=false;setBusy(false);}
  }
  return <div className="social-hub stack"><PageHeader title={t("Планирование по аккаунтам","Plan across accounts")}
    actions={<ButtonLink to="/connections">{t("Подключения","Connections")}</ButtonLink>} />
    <nav className="btn-row" aria-label={t("Рабочая область планирования","Planning workspace")}>
      {(["batch","calendar","daily"] as const).map((id,i)=><Button key={id} disabled={busy} aria-pressed={tab===id}
        onClick={()=>setTab(id)}>{[t("Пакет публикаций","Publication batch"),t("Общий календарь","All-account calendar"),t("Ежедневные задания","Daily assignments")][i]}</Button>)}</nav>
    {tab==="batch" && <>
      <Card title={t("Подготовить аккаунт","Prepare an account")}><Field htmlFor="batch-account" label={t("Контент-аккаунт","Content account")}>
        <select ref={picker} id="batch-account" className="input" disabled={busy||!!result} value={picked} onChange={e=>{setSlug(e.target.value);setPreview(null);}}>
          <option value="">{t("Выберите аккаунт","Choose an account")}</option>
          {accounts.filter(row=>row.status==="ACTIVE").map(row=><option key={row.id} value={row.slug}>{row.name}</option>)}</select></Field></Card>
      {picked && <AccountPlan key={picked} slug={picked} busy={busy} stage={row=>{
        changeDrafts([...drafts.filter(r=>r.slug!==row.slug),row]);setSlug("");picker.current?.focus();
      }} />}
      <Card title={t("Проверка пакета","Batch review")}><div className="stack">
        {!drafts.length && <p>{t("Добавьте точный мастер и назначения хотя бы одного аккаунта.","Stage one or more accounts with an exact master and destinations.")}</p>}
        <ul className="social-list">{drafts.map(row=><li key={row.slug}><strong>{accounts.find(a=>a.slug===row.slug)?.name ?? row.slug}</strong>
          <p>{row.masterLabel} · {row.plan.local_time} · {row.plan.timezone}</p>
          <code>{row.plan.master.sha256}</code><ul>{row.plan.targets.map((d,i)=><li key={d.connection_id}>{row.labels[i]} · {d.text}
            {Object.entries(d.settings??{}).map(([k,v])=><small key={k}> · {k}={v}</small>)}</li>)}</ul>
          {!result && <Button size="sm" disabled={busy} onClick={()=>changeDrafts(drafts.filter(r=>r.slug!==row.slug))}>{t("Убрать из пакета","Remove from batch")}</Button>}
        </li>)}</ul>
        {error && <p role="alert">{error}</p>}
        {accepted && !result && <p role="status">{t("Предварительная проверка пройдена. Заданий ещё нет.","Preview verified. Jobs have not been scheduled yet.")}</p>}
        {!!preview && !accepted && <p role="alert">{t("Ответ проверки не совпал с пакетом.","The preview does not match the staged plans.")}</p>}
        {result ? <div role="status" ref={receipt} tabIndex={-1}>{t("Запланировано локальных заданий","Local jobs scheduled")} · {result.entries.reduce((n,r)=>n+r.jobs.length,0)}
          <div className="btn-row">{result.entries.map(row=><Link key={row.slug} to={accountPath(row.slug,"social")}>{row.slug}</Link>)}</div>
          <Button onClick={()=>changeDrafts([])}>{t("Новый пакет","Start another batch")}</Button></div>
          : <div className="btn-row"><Button disabled={busy||!!picked||!plans.length} onClick={()=>void submit(false)}>
            {t("Проверить пакет","Preview batch")}</Button>
          <Button variant="primary" disabled={busy||!!picked||!accepted} onClick={()=>void submit(true)}>
            {t("Подтвердить локальное расписание","Confirm local schedule")}</Button></div>}
      </div></Card></>}
    {tab==="calendar" && <PortfolioCalendar />}
    {tab==="daily" && <DailyBatch />}
  </div>;
}

function PortfolioCalendar() {
  const t=useLocalCopy(), {accounts}=useCurrentAccount();
  const {lang,locale}=useI18n(), names=socialCopy[lang].states;
  const [only,setOnly]=useState("");
  const selected=accounts.filter(a=>!only||a.slug===only);
  const qs=useQueries({queries:selected.map(a=>({queryKey:["social",a.slug],retry:false,
    queryFn:({signal}:{signal:AbortSignal})=>api<Hub>(socialPath(a.slug),"GET",undefined,{signal})}))});
  const jobs=qs.flatMap((q,i)=>(q.data?.jobs??[]).map(job=>({job,account:selected[i]!,tz:q.data!.timezone})))
    .sort((a,b)=>Date.parse(a.job.scheduled_at)-Date.parse(b.job.scheduled_at));
  return <Card title={t("Календарь публикаций","Publishing calendar")}><div className="stack"><Field label={t("Показать аккаунты","Show accounts")} htmlFor="calendar-filter">
    <select className="input" id="calendar-filter" value={only} onChange={e=>setOnly(e.target.value)}>
      <option value="">{t("Все","All")}</option>{accounts.map(a=><option key={a.id} value={a.slug}>{a.name}</option>)}</select></Field>
    {qs.some(q=>q.isPending) && <p role="status">{t("Загрузка расписаний…","Loading schedules…")}</p>}
    {qs.some(q=>q.isError) && <p role="alert">{t("Часть расписаний недоступна.","Some account schedules are unavailable.")}</p>}
    {qs.every(q=>q.isSuccess) && !jobs.length && <p>{t("Запланированных заданий нет.","No scheduled jobs.")}</p>}
    <ul className="social-list">{jobs.map(({job,account,tz})=><li key={job.id}><strong>{account.name} · {job.platform}</strong>
      <p><time dateTime={job.scheduled_at}>{new Intl.DateTimeFormat(locale,{timeZone:tz,dateStyle:"short",timeStyle:"short"}).format(new Date(job.scheduled_at))}</time> · {tz} · {Object.hasOwn(names,job.state)?names[job.state as keyof typeof names]:job.state}</p>
      <p>{job.text}</p><Link to={accountPath(account.slug,"social")}>{t("История и действия","History and actions")}</Link></li>)}</ul>
  </div></Card>;
}
