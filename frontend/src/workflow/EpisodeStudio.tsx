import { useCallback, useRef, useState, type ReactNode } from "react";
import { useQuery, useMutation, type UseQueryResult } from "@tanstack/react-query";
import { useControlOrigin } from "../layout/controlVisit";
import { Link, useSearchParams } from "react-router-dom";
import { api, ApiError, errorMessage } from "../api/client";
import type { Account } from "../api/types";
import { Button, Card, SkeletonRows } from "../components/primitives";
import { accountPath } from "../layout/AccountContext";
import { useControl } from "../layout/control";
import { useLocalCopy } from "../pages/socialTools";
import { useI18n } from "../i18n";
import { useReadRecovery } from "./useReadRecovery";
import { ResultLink, ReviewTarget } from "./ExportTarget";
import type { CheckedGraph } from "./GraphBinding";
import type { Graph, Text } from "./graph";

type Pin = { id:string; version:number; sha256:string };
type Plan = Pin & { name:string };
type Saved = Pin & { account_id:string; graph:Graph & {revision:number;flow_id:string}; topic:string;
  day:string; timezone:string; plan:Plan; voice:string; video:string; profile_version:number };
type History = {account_id:string; timezone:string; profile_version:number; plans:Plan[]; versions:Saved[]};
type Child = {stage:string; job_id:string; state:string; scene_id:string|null; attempts:number};
type Run = {schema:string; account_id:string; slug:string; pin:Pin; state:string; phase:string|null;
  scheduled_at?:string; local_time?:string; awaiting_time?:boolean;
  local_session:boolean; job_id:string|null; entry_id:string|null; children:Child[]; recordings?:number;
  master:string|null; master_sha256:string|null; reason?:string; plan_sha256?:string; script_sha256?:string;
  review:{run_id:string;item_id:string;edit_version_id:string}|null};

const pin = ({id,version,sha256}:Pin) => ({id,version,sha256});
const params = (s:Pin) => new URLSearchParams({id:s.id,version:String(s.version),sha256:s.sha256});
const dest = (s:Pin) => "?view=episodes&"+params(s);
const hash = /^[a-f0-9]{64}$/;
const root = (a:Account) => "/api/accounts/"+encodeURIComponent(a.slug)+"/social/daily/story-workflow/graphs";
const path = (a:Account) => accountPath(a.slug,"workflow-studio");
const queue = (a:Account,job:string) => "/queue?"+new URLSearchParams({account:a.slug,job});

type HistoryProps = {account:Account;children:(data:History,locked:boolean)=>ReactNode};
const text=(value:unknown):value is string=>typeof value==="string" && value.trim().length>0;
const validPin=(p:Pin)=>text(p?.id) && Number.isSafeInteger(p.version) && p.version>0 && text(p.sha256) && hash.test(p.sha256);
const validPlan=(p:Plan)=>validPin(p) && text(p.name);

function validHistory(data:History,account:Account) {
  if(data?.account_id!==account.id || !Array.isArray(data.plans) || !data.plans.every(validPlan) ||
     !Array.isArray(data.versions) || !Number.isSafeInteger(data.profile_version) || !text(data.timezone)) return false;
  try { new Intl.DateTimeFormat("sv-SE",{timeZone:data.timezone}); } catch { return false; }
  const seen=new Set<string>();
  for(const v of data.versions){
    if(!validPin(v) || v.account_id!==account.id || v.graph?.flow_id!==v.id ||
       !Number.isSafeInteger(v.graph.revision) || !validPlan(v.plan) || !text(v.topic) ||
       !text(v.day) || !text(v.timezone) || !text(v.voice)) return false;
    const key=v.id+":"+v.version;
    if(seen.has(key)) return false;
    seen.add(key);
  }
  return true;
}

function useEpisodeRead(query:UseQueryResult, title:string, malformed=false) {
  const t=useLocalCopy();
  const {issue,region,target}=useReadRecovery<HTMLDivElement>(query,title,malformed,
    t("Повторная проверка не запустит выпуск.","Checking again will not start the episode."));
  const content=useCallback((node:HTMLDivElement|null)=>{
    target.current=node;
    return region(node);
  },[region,target]);
  return {issue,content};
}

// Drop the whole history observer if account access fails. Only a fresh
// successful history read may resolve a version and start polling its job.
function EpisodeHistory({account,children}:HistoryProps) {
  const t=useLocalCopy();
  const center=useControl();
  const access=useEpisodeRead(center,t("Не удалось проверить доступ к аккаунту","Could not check account access"));
  if(access.issue) return access.issue;
  if(center.isPending) return <SkeletonRows rows={2}/>;
  const scope=center.data?.items.get(account.slug);
  if(scope?.permissions.read!==true) return <div role="alert" tabIndex={-1} ref={access.content}>
    {t("Аккаунт недоступен. Проверьте права доступа.","Account unavailable. Check your access.")}</div>;
  const locked=!!center.data?.paused || scope.status!=="ACTIVE" || account.status!=="ACTIVE";
  return <div ref={access.content} tabIndex={-1} role="group" aria-label={account.name}>
    <HistoryRead account={account}>{data=>children(data,locked)}</HistoryRead>
  </div>;
}

function HistoryRead({account,children}:{account:Account;children:(data:History)=>ReactNode}) {
  const t=useLocalCopy();
  const list=useQuery({queryKey:["episode-graphs",account.id,account.slug],gcTime:0,retry:false,
    // Back from the graph check can transfer a fresh cache entry in the same commit.
    // This screen only resolves a pin after a read since its own mount.
    refetchOnMount:"always",
    queryFn:({signal})=>api<History>(root(account),"GET",undefined,{signal})});
  const read=useEpisodeRead(list,t("Не удалось загрузить выпуски из темы","Could not load episodes from topics"),
    list.isSuccess && !validHistory(list.data,account));
  if(read.issue) return read.issue;
  if(!list.isSuccess || !list.isFetchedAfterMount) return <p role="status">{t("Загружаем планы…","Loading plans…")}</p>;
  return <div ref={read.content} tabIndex={-1} role="group" aria-label={t("Выпуски из темы","Episodes from topics")}>
    {children(list.data)}
  </div>;
}

function problem(error:unknown,t:Text,fallback?:string) {
  const detail=error instanceof ApiError && error.code ? error.code : errorMessage(error);
  if (/DAILY_DAY_ALREADY_PINNED/.test(detail))
    return t("Этот день занят другим выпуском. Сохраните граф на другую дату.",
             "Another entry owns this day. Save the graph with another date.");
  if (/DAILY_GRAPH_TIME_PAST/.test(detail))
    return t("Выберите будущее время по часовому поясу аккаунта или сохраните выпуск на другую дату.",
             "Choose a future time in the account time zone or save the episode for another date.");
  if (/SOCIAL_DST_TIME_AMBIGUOUS_OR_MISSING/.test(detail))
    return t("Из-за перевода часов эта минута пропущена или повторяется. Укажите другое время.",
             "The clocks change at this time. Choose a minute that occurs only once.");
  if (/DAILY_GRAPH_PROFILE_TIME/.test(detail))
    return t("Для этого дня выберите время из расписания Daily.","Use the time in the Daily schedule for this date.");
  if (/DAILY_GRAPH_TIME_CONFLICT/.test(detail))
    return t("У выпуска уже есть задание. Проверьте его время.","This episode already has a job. Check its time.");
  if (/DAILY_GRAPH_PROFILE/.test(detail))
    return t("Граф не совпадает с текущим расписанием Daily. Проверьте тему, план и настройки.",
             "The Daily schedule is incompatible. Check its topic, plan and settings.");
  return fallback ?? errorMessage(error);
}

export function EpisodeBinding({account,...props}: CheckedGraph & {account:Account}) {
  const {t,graph}=props;
  const idea=graph.nodes.find(n=>n.kind==="idea")?.note;
  if (!idea || !/^[А-Яа-яЁё0-9 .,!?«»—–:()…№%\-]+$/.test(idea) || !/[А-Яа-яЁё]/.test(idea) ||
      idea.trim()!==idea || idea.length>100 || graph.nodes.some(n=>n.kind!=="idea" && n.note ||
        (n.setting||"0")!==({script:"2",video:"1"}[n.kind as string]??"0")))
    return <p role="alert">{t("Нужна одна тема на русском до 100 знаков. Оставьте настройки «Выпуск из темы» и заполните только узел «Тема».",
      "Use one Russian topic up to 100 characters. Keep the episode preset and fill in the idea only.")}</p>;
  return <EpisodeHistory account={account}>{(data,locked)=>locked ?
    <p role="alert">{t("Проверьте доступ и паузу аккаунта.","Check account access and pause status.")}</p> :
    <SaveEpisode {...props} account={account} topic={idea} data={data}/>}</EpisodeHistory>;
}

function SaveEpisode({graph,flowId,revision,fresh,t,account,topic,data}:CheckedGraph &
  {account:Account; topic:string; data:History}) {
  const [selected,select]=useState("");
  const [day,date]=useState(()=>new Intl.DateTimeFormat("sv-SE",{timeZone:data.timezone}).format(new Date()));
  const plan=data.plans.find(p=>String(params(p))===selected);
  const expected=Math.max(0,...data.versions.filter(v=>v.id===flowId).map(v=>v.version));
  const save=useMutation({retry:false,mutationFn:async()=>{
    if(!plan || !day || !fresh()) throw Error(t("Проверьте граф заново.","Check the graph again."));
    const v=await api<Saved>(root(account),"POST",{
      confirmed:true,day,timezone:data.timezone,profile_version:data.profile_version,
      plan_id:plan.id,plan_version:plan.version,plan_sha256:plan.sha256,expected_version:expected,
      max_external_cost_usd_micros:0,graph:{...graph,flow_id:flowId,revision},
    });
    if (v.account_id!==account.id || v.id!==flowId || v.version!==expected+1 || !hash.test(v.sha256) ||
        v.graph.revision!==revision || v.topic!==topic || v.day!==day || v.plan.sha256!==plan.sha256)
      throw Error(t("Версия не подтверждена.","Version not verified."));
    return v;
  }});
  return <section className="wf-stack">
    <h3>{t("Выпуск из темы","Episode from topic")}</h3>
    <p>{account.name} · {topic}</p>
    <p>Qwen → Wan 288 × 512 → Piper → FFmpeg → Review · 0 USD</p>
    {data.plans.length===0 ? <p role="alert">{t(
      "В библиотеке создайте план RU 9:16 без референсов с вымышленным персонажем и голосом Piper Денис. Нужны три сцены по пять секунд.",
      "In the library create a RU 9:16 plan without references, one fictional character and Piper Denis. Use three five-second scenes.")}</p> :
    <>
      <label>{t("План Daily","Daily plan")}
        <select value={selected} disabled={save.isPending || !!save.data} onChange={e=>select(e.target.value)}>
          <option value="">{t("Выберите версию","Choose version")}</option>
          {data.plans.map(p=><option key={String(params(p))} value={String(params(p))}>{p.name} · v{p.version} · {p.sha256.slice(0,8)}</option>)}
        </select>
      </label>
      <label>{t("День выпуска","Entry date")} · {data.timezone}
        <input type="date" disabled={save.isPending || !!save.data} value={day} onChange={e=>date(e.target.value)}/>
      </label>
      {plan && <p>{plan.name} · v{plan.version} · {plan.sha256.slice(0,12)}</p>}
      <p>{t("Разовый выпуск на выбранную дату. После сохранения выберите запуск сразу или по времени. Регулярное расписание Daily останется прежним.",
            "One entry on the selected date. After saving, start now or schedule a time. The recurring Daily schedule stays unchanged.")}</p>
      {save.data ? <a className="btn hot" href={path(account)+dest(save.data)}>{t("Открыть выпуск","Open episode")} v{save.data.version}</a> :
       <button className="hot" disabled={!plan||!day||save.isPending} onClick={()=>save.mutate()}>{t("Сохранить выпуск","Save episode")}</button>}
      {save.isError && <p role="alert">{problem(save.error,t)}</p>}
    </>}
  </section>;
}

export function EpisodeStudio({account}:{account:Account}) {
  const t=useLocalCopy();
  const [query]=useSearchParams();
  const origin = useControlOrigin(account);
  const keys=["id","version","sha256"];
  const targeted=keys.some(k=>query.has(k));
  return <main className="export-studio">
    <nav>
      <Link state={origin} to="/?control=1">{t("Диспетчерская","Control Center")}</Link>
      <Link to={path(account)}>Workflow Studio</Link>
      <Link state={origin} to="?view=exports">{t("Сохранённые экспорты Daily","Saved Daily exports")}</Link>
    </nav>
    <div className="export-heading">
      <h1>{t("Выпуски из темы","Episodes from topics")} · {account.name}</h1>
      {targeted && <Link state={origin} to="?view=episodes">{t("Все версии","All versions")}</Link>}
    </div>
    <EpisodeHistory account={account}>{(data,locked)=>{
      const saved=targeted && query.getAll("view").length===1 && data.versions.find(v=>
        keys.every(k=>query.getAll(k).length===1 && params(v).get(k)===query.get(k)));
      if(targeted && !saved) return <Card><p role="alert">
        {t("Аккаунт или версия недоступны.","Account or version unavailable.")}</p></Card>;
      if(saved) return <Episode key={String(params(saved))} account={account} saved={saved} locked={locked}/>;
      return <Card>{data.versions.length===0 ?
        <p>{t("В Workflow Studio выберите «Выпуск из темы», укажите идею и проверьте связи.",
              "Choose Episode from topic in Workflow Studio, enter the idea and check the graph.")}</p> :
        data.versions.map(v=><p key={String(params(v))}><Link state={origin} to={dest(v)}>
          {v.day} · {v.topic} · v{v.version} · {v.sha256.slice(0,8)}
        </Link></p>)}</Card>;
    }}</EpisodeHistory>
  </main>;
}

function progress(run:Run,t:Text) {
  switch(run.phase) {
    case "SCRIPT": return run.children[0]?.state==="COMPLETED" ?
      t("Сохраняем сценарий","Saving script") : t("Сценарий Qwen","Qwen script");
    case "SCENES": return t("Видеодубли Wan","Wan video takes");
    case "DIALOGUE": return t("Озвучка Piper","Piper voice");
    case "ASSEMBLY": return t("Монтаж FFmpeg","FFmpeg edit");
    case "MASTER": return t("Создание мастера","Rendering master");
    case "READY": return t("Мастер в Review","Master in Review");
    default: return t("Выпуск","Episode");
  }
}

function Episode({account,saved:s,locked}:{account:Account;saved:Saved;locked:boolean}) {
  const t=useLocalCopy();
  const {t:messages}=useI18n();
  const states:Record<string,string>=messages.enums.jobState;
  const [rights,agree]=useState(false);
  const [later,setLater]=useState(false);
  const [minute,setMinute]=useState("");
  const missingTime=later && !minute;
  const masterRetry=useRef(false);
  const url=root(account)+"/run";
  const trace=useQuery({queryKey:["studio-episode",account.id,url,String(params(s))],retry:false,gcTime:0,
    queryFn:async({signal})=>{
      const r=await api<Run>(url+"?"+params(s),"GET",undefined,{signal});
      if(r?.schema!=="studio-episode-run/1" || r.account_id!==account.id || r.slug!==account.slug ||
         !validPin(r.pin) || String(params(s))!==String(params(r.pin)) ||
         !text(r.state) || typeof r.local_session!=="boolean" ||
         !Array.isArray(r.children) || r.children.some(c=>!text(c?.job_id) || !text(c.state)) ||
         (r.state==="NOT_STARTED" ? r.job_id!==null || r.entry_id!=null : !text(r.job_id) || !text(r.entry_id)) ||
         (r.state==="COMPLETED" && (r.phase!=="READY" || !text(r.master) ||
           !text(r.master_sha256) || !hash.test(r.master_sha256) || !text(r.review?.item_id) ||
           !text(r.review?.edit_version_id) || !text(r.review?.run_id)))) {
        throw Error(t("Версия изменилась.","Version mismatch."));
      }
      return r;
    },
    refetchInterval:q=>q.state.data?.job_id && !["COMPLETED","FAILED","CANCELLED","DEAD_LETTER"].includes(q.state.data.state) ? 6000 : false});
  const stateRead=useEpisodeRead(trace,problem(trace.error,t,
    t("Не удалось проверить состояние выпуска","Could not check episode status")));
  const run=trace.data;
  const ready=!!run && run.state==="NOT_STARTED" && !run.job_id && run.local_session && !locked;
  const launch=useMutation({retry:false,mutationFn:async()=>{
    if(!ready || !rights || missingTime || trace.isError) throw Error(t("Проверьте условия запуска.","Recheck launch requirements."));
    return api<{job_id:string;entry_id:string}>(later ? root(account)+"/schedule" : url,"POST",{
      ...(later ? {local_time:minute} : {}),
      pin:pin(s),confirmed:true,rights_confirmed:true,max_external_cost_usd_micros:0,
    });
  },onSettled:async()=>{agree(false); await trace.refetch();}});
  const conflict=launch.data && (launch.data.job_id!==run?.job_id || launch.data.entry_id!==run?.entry_id);
  return <Card><div className="stack-sm">
    <h2>{s.topic}</h2>
    <div className="export-meta">
    <p>{s.day} · {s.timezone} · {account.slug} · v{s.version} · SHA-256 {s.sha256}</p>
    <p>{s.plan.name} · v{s.plan.version} · {s.plan.sha256.slice(0,12)} · {t("Граф","Graph")} v{s.graph.revision}</p>
    <p>Qwen → Wan 288 × 512 (3 × 5 {t("с","s")}) → Piper · {s.voice} → FFmpeg → Review</p>
    </div>
    <p>{t("Локально, 0 USD. Без одобрения и публикации.","Local only, USD 0. No approval or publishing.")}</p>
    {stateRead.issue || (trace.isPending ? <p role="status">{t("Проверяем задание…","Checking status…")}</p> :
      <div className="stack-sm" ref={stateRead.content} tabIndex={-1} role="group"
        aria-label={t("Состояние выпуска","Episode status")}>
      {!run || conflict ? <>
        <p role="alert">{t("Связь с заданием не подтверждена.","Job could not be verified.")}</p>
        <Button disabled={trace.isFetching} onClick={()=>void trace.refetch({cancelRefetch:false})}>{t("Проверить состояние","Check status")}</Button>
      </> : run.job_id ? <>
        {run.local_time && <p><time dateTime={run.scheduled_at}>{s.day} · {run.local_time} · {s.timezone}</time></p>}
        {run.awaiting_time ? <p role="status">{t("Запланировано. Задание можно отменить в Queue.",
          "Scheduled. You can cancel the job in Queue.")}</p> :
        <p role="status">{states[run.state]??run.state} · {progress(run,t)} · Wan {run.children.filter(c=>c.scene_id && c.state==="COMPLETED").length}/3 · Piper {run.recordings??0}/3</p>}
        {run.local_time && !run.local_session && ["QUEUED","WAITING_RESOURCE"].includes(run.state) &&
          <p role="alert">{t("Для продолжения откройте Factory.exe с включённым режимом «Локальная GPU».",
            "To continue, open Factory.exe with Local GPU enabled.")}</p>}
        <ResultLink to={queue(account,run.job_id)}>{t("Открыть задание в Queue","Open job in Queue")}</ResultLink>
        {run.reason && !/^EPISODE_WAITING_(SCRIPT|SCENES|ASSEMBLY|MASTER)$/.test(run.reason) &&
          <p role="alert">{run.reason==="DAILY_SLOT_EXPIRED" ? t("Время запуска истекло. Сохраните выпуск на другую дату.",
            "The start window expired. Save the episode for another date.") : run.reason}</p>}
        {run.script_sha256 && <p>{t("Сценарий","Script")} · {run.script_sha256.slice(0,12)} · {t("План","Plan")} · {run.plan_sha256?.slice(0,12)}</p>}
        <ol>{run.children.map((c,i)=><li key={c.job_id}>
          <ResultLink inline to={queue(account,c.job_id)}>{c.scene_id ? "Wan · "+i : i===0 ? "Qwen" : "FFmpeg"}</ResultLink>
          {" · "}{states[c.state]??c.state}
        </li>)}</ol>
        {run.state==="COMPLETED" && run.review && run.master && run.master_sha256 &&
          <><p>MP4 · SHA-256 {run.master_sha256}</p>
            <ReviewTarget slug={account.slug} review={run.review} expected={run.master} queueRetry={masterRetry}/></>}
      </> :
      !ready ? <p role="alert">{locked ? t("Запуск приостановлен.","Launch paused.") :
        t("Откройте Factory.exe с включённым режимом «Локальная GPU».","Open Factory.exe with Local GPU enabled.")}</p> :
      <div className="stack-sm">
        <label className="export-consent"><input type="checkbox" checked={later} disabled={launch.isPending}
          onChange={e=>{setLater(e.target.checked);agree(false);launch.reset();}}/>
          {t("Запустить по расписанию","Schedule a start time")}</label>
        {later && <div className="export-meta">
          <div className="episode-time">
            <label htmlFor="episode-minute">{t("Время запуска","Start time")}</label>
            <input id="episode-minute" type="time" required value={minute} disabled={launch.isPending}
              onChange={e=>{setMinute(e.target.value);agree(false);launch.reset();}}/>
            {s.day} · {s.timezone}
          </div>
          <p>{t("Один запуск. Оставьте ПК и Factory.exe включёнными с локальной GPU. После перезапуска снова выберите локальную GPU.",
                "Runs once. Keep the PC and Factory.exe running with Local GPU enabled. Select Local GPU again after restarting.")}</p>
          <p>{t("После простоя выпуск может стартовать в течение 6 часов, но только в тот же день.",
                "After downtime the episode can start up to 6 hours late on the same local day.")}</p>
        </div>}
        <label className="export-consent"><input type="checkbox" checked={rights} disabled={launch.isPending||missingTime} onChange={e=>agree(e.target.checked)}/>
          {t("Подтверждаю права на материалы и озвучку этого выпуска.","I confirm rights to the material and voice of this episode.")}</label>
        <p><Button disabled={!rights||missingTime||launch.isPending} onClick={()=>launch.mutate()}>{later ? t("Запланировать выпуск","Schedule episode") : t("Запустить до Review","Run to Review")}</Button></p>
        {launch.isError && <p role="alert">{problem(launch.error,t)}</p>}
      </div>}
      </div>)}
  </div></Card>;
}
