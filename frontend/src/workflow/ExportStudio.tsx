import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Clapperboard, Workflow } from "lucide-react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type { Account } from "../api/types";
import { Button, ButtonLink, Card, SkeletonRows } from "../components/primitives";
import { useCurrentAccount, accountPath } from "../layout/AccountContext";
import { useControl } from "../layout/control";
import { useLocalCopy } from "../pages/socialTools";
import { useExportVersions, type EditPin } from "./exportRun";
import { ExportExecution } from "./ExportExecution";
import "./export.css";

interface Entry {id:string; day:string; slot:number; plan_name:string; plan_version:number; scenario:string}
const hash = /^[a-f0-9]{64}$/;
const valid = (v:EditPin) => Number.isSafeInteger(v.version) && v.version > 0 &&
  hash.test(v.sha256) && hash.test(v.source_sha256) && hash.test(v.capability_sha256) &&
  !!v.source_job_id && !!v.connection_id && Number.isSafeInteger(v.audio_kbps);

export function ExportStudio({account}:{account:Account}) {
  const {slug} = account;
  const {accounts} = useCurrentAccount();
  const t = useLocalCopy();
  const [params, setParams] = useSearchParams();
  const go = useNavigate();
  const center = useControl();
  const profile = center.data?.items.get(slug);
  const scope = !center.isError && profile?.permissions.read === true;
  const before = params.get("before");
  const previous: Record<string,string> = before ? {before} : {};
  const root = "/api/accounts/"+encodeURIComponent(slug)+"/social/daily";
  const list = useQuery({
    queryKey:["studio-entries",slug,before], enabled:scope, retry:false, gcTime:0,
    queryFn:({signal})=>api<{entries:Entry[]}>(root+(before?"?before="+encodeURIComponent(before):""),"GET",undefined,{signal}),
  });
  const entries = list.data?.entries ?? [];
  const selected = params.get("entry");
  const entry = entries.find(e=>e.id===selected);
  const invalid = ["view","entry","version","sha256","before"].some(k=>params.getAll(k).length>1)
    || (!selected && (params.has("version") || params.has("sha256")));
  const older = entries.at(-1)?.day;
  const locked = center.data?.paused || profile?.status !== "ACTIVE" || account.status !== "ACTIVE";
  return <main className="export-studio">
    <nav>
      <Link to="/?control=1"><ArrowLeft size={16}/> {t("Диспетчерская","Control Center")}</Link>
      <Link to={accountPath(slug,"workflow-studio")}><Workflow size={16}/> Workflow Studio</Link>
      <Link to="?view=episodes">{t("Выпуски из темы","Episodes from topics")}</Link>
    </nav>
    <div className="export-heading">
      <div><h1>{t("Сохранённые экспорты", "Saved exports")}</h1>
        <p>{t("Сборка Daily → локальный FFmpeg → Review", "Daily edit → local FFmpeg → Review")}</p></div>
      <label>{t("Аккаунт","Account")}
        <select className="input" value={slug} onChange={e=>go(accountPath(e.target.value,"workflow-studio")+"?view=exports")}>
          {accounts.filter(a=>a.slug===slug || !center.isError && center.data?.items.get(a.slug)?.permissions.read)
            .map(a=><option key={a.id} value={a.slug}>{a.name} · {a.slug}</option>)}
        </select>
      </label>
    </div>
    {center.isPending ? <SkeletonRows rows={2}/> :
      !scope || invalid ? <Card><p role="alert">{t("Аккаунт или ссылка недоступны. Выберите профиль в диспетчерской.",
        "Account or link unavailable. Select a profile in Control Center.")}</p></Card> :
      <div className="export-grid">
        <Card>
          <div className="stack-sm">
            <h2>{t("Выпуск Daily","Daily entry")}</h2>
            <label>{t("Выпуск","Entry")}
              <select className="input" value={entry?.id??""} onChange={e=>setParams(e.target.value ? {view:"exports", ...previous, entry:e.target.value} : {view:"exports", ...previous})}>
                <option value="">{t("Выберите выпуск","Choose an entry")}</option>
                {entries.map(e=><option key={e.id} value={e.id}>{e.day} · {e.slot} · {e.plan_name}</option>)}
              </select>
            </label>
            {entry && <p>{entry.scenario}</p>}
            {older && new Set(entries.map(e=>e.day)).size>=50 &&
              <Button variant="ghost" onClick={()=>setParams({view:"exports",before:older})}>{t("Ранее","Older")}</Button>}
            {before && <Button variant="ghost" onClick={()=>setParams({view:"exports"})}>{t("Новые выпуски","Recent entries")}</Button>}
            <ButtonLink icon={<Clapperboard />} to={accountPath(slug,"daily")+(entry?"?entry="+encodeURIComponent(entry.id):"")}>
              {t("Открыть в Daily","Open in Daily")}</ButtonLink>
          </div>
        </Card>
        <Card>
          {locked && <p role="status">{t("Пауза. Запуск недоступен.","Paused. Cannot start.")}</p>}
          {list.isError || (selected && !list.isPending && !entry) ?
            <p role="alert">{t("Выпуск недоступен. Проверьте аккаунт и дату.","Entry unavailable. Check the account and date.")}</p> :
          list.isPending ? <SkeletonRows rows={2}/> :
          !entry ? <p>{entries.length ? t("Выберите выпуск, затем версию экспорта.","Choose an entry, then an export version.")
            : t("Подготовьте выпуск и сохраните версию экспорта в Daily.","Prepare an entry and save an export version in Daily.")}</p> :
          <Versions key={entry.id+":"+locked} account={account} entry={entry.id} path={root+"/entries/"+encodeURIComponent(entry.id)+"/assembly/workflow"}
            locked={locked || list.isFetching} />}
        </Card>
      </div>}
  </main>;
}

function Versions({account,entry,path,locked}:{account:Account;entry:string;path:string;locked:boolean}) {
  const t = useLocalCopy();
  const [params,setParams] = useSearchParams();
  const history = useExportVersions(path);
  const versions = history.data?.versions ?? [];
  const version = params.get("version"), digest = params.get("sha256");
  const pin = versions.find(v=>String(v.version)===version && v.sha256===digest);
  const bad = history.isError || versions.some(v=>!valid(v)) ||
    new Set(versions.map(v=>v.version)).size!==versions.length;
  return <div className="stack-sm">
    <h2>{t("Версия экспорта","Export version")}</h2>
    <label>{t("Сохранённая версия","Saved version")}
      <select className="input" disabled={bad || history.isFetching} value={pin?.version??""} onChange={e=>{
        const chosen = versions.find(v=>String(v.version)===e.target.value);
        const next = new URLSearchParams({view:"exports",entry});
        if(params.has("before"))next.set("before",params.get("before")!);
        if(chosen){next.set("version",String(chosen.version)); next.set("sha256",chosen.sha256);}
        setParams(next);
      }}>
        <option value="">{t("Выберите версию","Choose a version")}</option>
        {!bad && versions.map(v=><option key={v.version} value={v.version}>v{v.version} · {v.graph ? "Daily → Review · " : ""}AAC {v.audio_kbps} · {v.sha256.slice(0,12)}</option>)}
      </select>
    </label>
    {history.isPending ? <SkeletonRows rows={2}/> :
      bad || (!pin && (version!==null || digest!==null)) ?
        <p role="alert">{t("Версия или SHA-256 не совпадает. Выберите сохранённую версию заново.",
          "Version or SHA-256 mismatch. Select a saved version again.")}</p> :
      pin ? <ExportExecution key={pin.sha256} account={account} path={path} pin={pin} locked={locked || history.isFetching}/> :
      !versions.length && <p>{t("В Daily откройте готовую сборку и сохраните версию в разделе «Версии экспорта · локальный звук».",
        "Open a completed Daily edit and save a version under Export versions · local audio.")}</p>}
  </div>;
}
