import { useCallback, useLayoutEffect, useRef } from "react";
import { useQuery, type UseQueryResult } from "@tanstack/react-query";
import { ArrowLeft, CircleAlert, Clapperboard, RotateCcw, Workflow } from "lucide-react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api, ApiError } from "../api/client";
import type { Account } from "../api/types";
import { Button, ButtonLink, Card, SkeletonRows } from "../components/primitives";
import { useI18n } from "../i18n";
import { useCurrentAccount, accountPath } from "../layout/AccountContext";
import { useControlOrigin } from "../layout/controlVisit";
import { useControl } from "../layout/control";
import { useLocalCopy } from "../pages/socialTools";
import { useExportVersions, type EditPin } from "./exportRun";
import { ExportExecution } from "./ExportExecution";
import "./export.css";

interface Entry {id:string; day:string; slot:number; plan_name:string; plan_version:number; scenario:string}
const hash = /^[a-f0-9]{64}$/;
const text = (value:unknown):value is string => typeof value==="string" && value.length>0;
const digestOf = (value:unknown) => text(value) && hash.test(value);
const valid = (v:EditPin) => Number.isSafeInteger(v.version) && v.version > 0 &&
  digestOf(v.sha256) && digestOf(v.source_sha256) && digestOf(v.capability_sha256) &&
  text(v.source_job_id) && text(v.connection_id) && Number.isSafeInteger(v.audio_kbps) &&
  (!v.graph || Number.isSafeInteger(v.graph.data?.revision));

// Keep the same retry button through a pending read, also when the first
// request failed without cached data. A retry never invokes an export action.
function useReadRecovery(query: UseQueryResult, title: string, malformed = false) {
  const t = useLocalCopy();
  const {t:messages} = useI18n();
  const target = useRef<HTMLSelectElement>(null);
  const restore = useRef(false);
  const retry = useRef<HTMLButtonElement>(null);
  // Only restore focus if it was in the region that disappeared.
  const region = useCallback((node: HTMLDivElement | null) => {
    if (node) return () => { restore.current = node.contains(document.activeElement); };
  }, []);
  const failed = query.isError || query.isPaused || (query.isPending && query.isFetched) || malformed;
  useLayoutEffect(() => {
    if (restore.current && document.activeElement === document.body) {
      (failed ? retry.current : target.current)?.focus();
    }
    restore.current = false;
  }, [failed]);

  const busy = query.fetchStatus !== "idle";
  const code = query.error instanceof ApiError ? query.error.status : null;
  const hint = query.isPaused ? t("Ждём подключения к сети.", "Waiting for a network connection.")
    : busy ? t("Обновляем данные…", "Refreshing data…")
    : code === 401 || code === 403 ? t("Проверьте права доступа к этому аккаунту.", "Check your access to this account.")
    : code === 404 ? t("Данные недоступны. Проверьте аккаунт и выпуск.", "Data unavailable. Check the account and entry.")
    : malformed ? t("Сервер вернул неполные данные. Загрузите их заново.", "The server returned incomplete data. Reload it to continue.")
    : t("Повторная загрузка не запустит экспорт.", "Retrying will not start an export.");

  const issue = failed && <div key="failure" ref={region} className="export-read-error">
    <div role={busy ? "status" : "alert"}>
      <strong><CircleAlert aria-hidden size={18}/>{title}</strong>
      <p>{hint}</p>
    </div>
    <Button ref={retry} aria-disabled={busy} icon={<RotateCcw/>}
      onKeyDown={e=>{ if (e.key==="Enter" && e.repeat) e.preventDefault(); }}
      onClick={()=>{ if (!busy) void query.refetch({cancelRefetch:false}); }}>
      {messages.common.tryAgain}
    </Button>
  </div>;
  return {issue, target, region};
}

export function ExportStudio({account}:{account:Account}) {
  const {slug} = account;
  const {accounts} = useCurrentAccount();
  const t = useLocalCopy();
  const [params] = useSearchParams();
  const go = useNavigate();
  const origin = useControlOrigin(account);
  const center = useControl();
  const profile = center.data?.items.get(slug);
  const scope = !center.isError && profile?.permissions.read === true;
  const selected = params.get("entry");
  const invalid = ["view","entry","version","sha256","before"].some(k=>params.getAll(k).length>1)
    || (!selected && (params.has("version") || params.has("sha256")));
  const access = useReadRecovery(center, t("Не удалось проверить доступ к аккаунту", "Could not check account access"));
  const locked = center.data?.paused || profile?.status !== "ACTIVE" || account.status !== "ACTIVE";
  return <main className="export-studio">
    <nav>
      <Link state={origin} to="/?control=1"><ArrowLeft size={16}/> {t("Диспетчерская","Control Center")}</Link>
      <Link to={accountPath(slug,"workflow-studio")}><Workflow size={16}/> Workflow Studio</Link>
      <Link state={origin} to="?view=episodes">{t("Выпуски из темы","Episodes from topics")}</Link>
    </nav>
    <div className="export-heading">
      <div><h1>{t("Сохранённые экспорты", "Saved exports")}</h1>
        <p>{t("Сборка Daily → локальный FFmpeg → Review", "Daily edit → local FFmpeg → Review")}</p></div>
      <label>{t("Аккаунт","Account")}
        <select ref={access.target} className="input" value={slug} onChange={e=>go(accountPath(e.target.value,"workflow-studio")+"?view=exports")}>
          {accounts.filter(a=>a.slug===slug || !access.issue && center.data?.items.get(a.slug)?.permissions.read)
            .map(a=><option key={a.id} value={a.slug}>{a.name} · {a.slug}</option>)}
        </select>
      </label>
    </div>
    {invalid ? <Card><p role="alert">{t("Проверьте ссылку на экспорт. Выберите выпуск и версию заново.",
        "Check the export link. Choose the entry and version again.")}</p>
        <Link className="btn" state={origin} to="?view=exports">{t("Выбрать выпуск","Choose an entry")}</Link></Card> :
      access.issue ? <Card>{access.issue}</Card> :
      center.isPending ? <SkeletonRows rows={2}/> :
      !scope ? <Card><p role="alert">{t("Аккаунт или ссылка недоступны. Выберите профиль в диспетчерской.",
        "Account or link unavailable. Select a profile in Control Center.")}</p></Card> :
      <div ref={access.region}><Entries account={account} locked={locked}/></div>}
  </main>;
}

// Losing access unmounts the account query. Recheck the entries before
// resolving a saved version, even if a previous query has cached data.
function Entries({account,locked}:{account:Account;locked:boolean}) {
  const t = useLocalCopy();
  const {slug} = account;
  const [params, setParams] = useSearchParams();
  const origin = useControlOrigin(account);
  const selected = params.get("entry");
  const before = params.get("before");
  const previous: Record<string,string> = before ? {before} : {};
  const root = "/api/accounts/"+encodeURIComponent(slug)+"/social/daily";
  const list = useQuery({
    queryKey:["studio-entries",slug,before], retry:false, gcTime:0, staleTime:0, refetchOnMount:"always",
    queryFn:({signal})=>api<{entries:Entry[]}>(root+(before?"?before="+encodeURIComponent(before):""),"GET",undefined,{signal}),
  });
  const raw = list.data?.entries;
  const malformed = list.isSuccess && (!Array.isArray(raw) || raw.some(e=>!text(e?.id) || !text(e.day) ||
    !Number.isSafeInteger(e.slot) || !text(e.plan_name) || (e.scenario!=null && typeof e.scenario!=="string")) ||
    new Set(raw.map(e=>e.id)).size!==raw.length);
  const daily = useReadRecovery(list, t("Не удалось загрузить выпуски Daily", "Could not load Daily entries"), malformed);
  if (before && list.error instanceof ApiError && list.error.status===422) {
    return <Card>
      <p role="alert">{t("Проверьте дату в ссылке или откройте новые выпуски.",
        "Check the date in the link or open recent entries.")}</p>
      <Link className="btn" state={origin} to="?view=exports">{t("Новые выпуски","Recent entries")}</Link>
    </Card>;
  }
  if (daily.issue) return <Card>{daily.issue}</Card>;
  const entries = list.isFetchedAfterMount ? raw ?? [] : [];
  const entry = entries.find(e=>e.id===selected);
  const older = entries.at(-1)?.day;
  return <div ref={daily.region} className="export-grid">
    <Card>
      <div className="stack-sm">
        <h2>{t("Выпуск Daily","Daily entry")}</h2>
        <label>{t("Выпуск","Entry")}
          <select ref={daily.target} className="input" value={entry?.id??""} onChange={e=>setParams(e.target.value ? {view:"exports", ...previous, entry:e.target.value} : {view:"exports", ...previous}, {state:origin})}>
            <option value="">{t("Выберите выпуск","Choose an entry")}</option>
            {entries.map(e=><option key={e.id} value={e.id}>{e.day} · {e.slot} · {e.plan_name}</option>)}
          </select>
        </label>
        {entry && <p>{entry.scenario}</p>}
        {older && new Set(entries.map(e=>e.day)).size>=50 &&
          <Button variant="ghost" onClick={()=>setParams({view:"exports",before:older}, {state:origin})}>{t("Ранее","Older")}</Button>}
        {before && <Button variant="ghost" onClick={()=>setParams({view:"exports"}, {state:origin})}>{t("Новые выпуски","Recent entries")}</Button>}
        <ButtonLink icon={<Clapperboard />} to={accountPath(slug,"daily")+(entry?"?entry="+encodeURIComponent(entry.id):"")}>
          {t("Открыть в Daily","Open in Daily")}</ButtonLink>
      </div>
    </Card>
    <Card>
      {locked && <p role="status">{t("Пауза. Запуск недоступен.","Paused. Cannot start.")}</p>}
      {selected && list.isFetchedAfterMount && !entry ?
        <p role="alert">{t("Выпуск недоступен. Проверьте аккаунт и дату.","Entry unavailable. Check the account and date.")}</p> :
      list.isPending || !list.isFetchedAfterMount ? <SkeletonRows rows={2}/> :
      !entry ? <p>{entries.length ? t("Выберите выпуск, затем версию экспорта.","Choose an entry, then an export version.")
        : t("Подготовьте выпуск и сохраните версию экспорта в Daily.","Prepare an entry and save an export version in Daily.")}</p> :
      <Versions key={entry.id+":"+locked} account={account} entry={entry.id} path={root+"/entries/"+encodeURIComponent(entry.id)+"/assembly/workflow"}
        locked={locked || list.isFetching} />}
    </Card>
  </div>;
}

function Versions({account,entry,path,locked}:{account:Account;entry:string;path:string;locked:boolean}) {
  const t = useLocalCopy();
  const [params,setParams] = useSearchParams();
  const origin = useControlOrigin(account);
  const history = useExportVersions(path);
  const raw = history.data?.versions;
  const malformed = history.isSuccess && (!Array.isArray(raw) || raw.some(v=>!v || !valid(v)) ||
    new Set(raw.map(v=>v.version)).size!==raw.length);
  const read = useReadRecovery(history, t("Не удалось загрузить версии экспорта", "Could not load export versions"), malformed);
  const versions = !read.issue && history.isFetchedAfterMount ? raw ?? [] : [];
  const version = params.get("version"), digest = params.get("sha256");
  const pin = versions.find(v=>String(v.version)===version && v.sha256===digest);
  return <div className="stack-sm">
    <h2>{t("Версия экспорта","Export version")}</h2>
    {read.issue || <div className="stack-sm" ref={read.region}>
      <label>{t("Сохранённая версия","Saved version")}
        <select ref={read.target} className="input" disabled={history.isFetching} value={pin?.version??""} onChange={e=>{
          const chosen = versions.find(v=>String(v.version)===e.target.value);
          const next = new URLSearchParams({view:"exports",entry});
          if(params.has("before"))next.set("before",params.get("before")!);
          if(chosen){next.set("version",String(chosen.version)); next.set("sha256",chosen.sha256);}
          setParams(next, {state:origin});
        }}>
          <option value="">{t("Выберите версию","Choose a version")}</option>
          {versions.map(v=><option key={v.version} value={v.version}>v{v.version} · {v.graph ? "Daily → Review · " : ""}AAC {v.audio_kbps} · {v.sha256.slice(0,12)}</option>)}
        </select>
      </label>
      {history.isPending || !history.isFetchedAfterMount ? <SkeletonRows rows={2}/> :
        !pin && (version!==null || digest!==null) ?
          <p role="alert">{t("Версия или SHA-256 не совпадает. Выберите сохранённую версию заново.",
            "Version or SHA-256 mismatch. Select a saved version again.")}</p> :
        pin ? <ExportExecution key={pin.sha256} account={account} path={path} pin={pin} locked={locked || history.isFetching}/> :
        !versions.length && <p>{t("В Daily откройте готовую сборку и сохраните версию в разделе «Версии экспорта · локальный звук».",
          "Open a completed Daily edit and save a version under Export versions · local audio.")}</p>}
    </div>}
  </div>;
}
