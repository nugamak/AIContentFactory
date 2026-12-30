import { useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api, errorMessage } from "../api/client";
import type { Account } from "../api/types";
import { accountPath } from "../layout/AccountContext";
import { useControl } from "../layout/control";
import { dailyGraph, insert, keyFor, parseShelf, readShelf, videoGraph, type Graph, type Text } from "./graph";
import { allowed, useExportTools, useExportVersions, type EditPin } from "./exportRun";

export type CheckedGraph = {graph: Graph; revision:number; flowId:string; fresh:()=>boolean; t:Text};
type Entry = {id:string; day:string; slot:number; plan_name:string};
type Inputs = CheckedGraph & {account:Account};

export function GraphBinding(props: Inputs) {
  const {account,t} = props;
  const control = useControl();
  const profile = control.data?.items.get(account.slug);
  const scope = !control.isError && profile?.permissions.read === true;
  const root = "/api/accounts/"+encodeURIComponent(account.slug)+"/social/daily";
  const list = useQuery({queryKey:["graph-entries",account.slug],enabled:scope,retry:false,gcTime:0,
    queryFn:({signal})=>api<{entries:Entry[]}>(root,"GET",undefined,{signal})});
  const [id,select] = useState("");
  const entries = list.data?.entries ?? [];
  const selected = entries.find(e=>e.id===id);
  if(control.isPending || scope && list.isPending)return <p role="status">{t("Загрузка…","Loading…")}</p>;
  if(!scope || list.isError || control.data?.paused || profile?.status!=="ACTIVE" || account.status!=="ACTIVE")
    return <p role="alert">{t("Проверьте доступ и паузу в диспетчерской.","Check access and pause status in Control Center.")}</p>;
  return <section className="wf-stack">
    <strong>{account.name} · {account.slug}</strong>
    <p>{t("Закрепите готовую сборку. Запуск и передача в Review подтверждаются отдельно.",
      "Pin a completed edit. Confirm execution and Review handoff separately.")}</p>
    <label>{t("Выпуск Daily","Daily entry")}
      <select value={selected?.id??""} onChange={e=>select(e.target.value)}>
        <option value="">{t("Выберите выпуск","Choose an entry")}</option>
        {entries.map(e=><option key={e.id} value={e.id}>{e.day} · {e.slot} · {e.plan_name}</option>)}
      </select>
    </label>
    {selected ? <Binding key={id} {...props} entry={id} path={root+"/entries/"+encodeURIComponent(id)+"/assembly/workflow"}/> :
      <a className="btn" href={accountPath(account.slug,"daily")}>{t("Подготовить выпуск в Daily","Prepare an entry in Daily")}</a>}
  </section>;
}

function Binding({graph,revision,flowId,account,entry,path,t,fresh}:Inputs & {entry:string;path:string}) {
  const [job,choose] = useState("");
  const [consent,setConsent] = useState("");
  const lock = useRef(false);
  const history = useExportVersions(path+"?sources=true");
  const tools = useExportTools(account.slug);
  const sources = history.data?.sources ?? [];
  const source = sources.find(s=>s.job_id===job);
  const expected = Math.max(0,...(history.data?.versions??[]).map(v=>v.version));
  const kbps = graph.nodes.find(n=>n.kind==="finalize")?.setting==="1" ? 128 : 96;
  const tool = tools.data?.schema==="factory.tools/1" && tools.data.tools.find(c=>
    c.tool_id==="daily.finalize" && c.connection_id==="ffmpeg-aac"+kbps && allowed(c));
  const identity = source && tool ? JSON.stringify([path,flowId,revision,job,source.sha256,expected,tool.capability_sha256]) : "";
  const save = useMutation({retry:false,mutationFn:async()=>{
    if(!source || !tool || !identity || identity!==consent || !fresh())
      throw new Error(t("Проверьте черновик и права заново.","Recheck the draft and rights."));
    const pin = await api<EditPin>(path,"POST",{
      confirmed:true,max_external_cost_usd_micros:0,expected_version:expected,
      source_job_id:job,source_sha256:source.sha256,connection_id:tool.connection_id,
      capability_sha256:tool.capability_sha256,graph:{...graph,flow_id:flowId,revision},
    });
    if(pin.graph?.data.flow_id!==flowId || pin.graph.data.revision!==revision ||
       pin.source_job_id!==job || pin.source_sha256!==source.sha256 ||
       pin.capability_sha256!==tool.capability_sha256 || pin.audio_kbps!==kbps ||
       !Number.isSafeInteger(pin.version) || pin.version<1 || !/^[a-f0-9]{64}$/.test(pin.sha256))
      throw new Error(t("Не удалось сверить сохранённую версию.","Unable to verify saved version."));
    return pin;
  },onSettled:async()=>{
    setConsent("");
    try { await history.refetch(); } finally { lock.current=false; }
  }});
  if(save.data) {
    const p = save.data;
    const search = new URLSearchParams({view:"exports",entry,version:String(p.version),sha256:p.sha256});
    return <><p role="status">{t("Граф сохранён","Graph saved")} · v{p.version} · {p.sha256.slice(0,12)}</p>
      <a className="btn hot" href={accountPath(account.slug,"workflow-studio")+"?"+search}>
        {t("Открыть сохранённый граф","Open saved graph")}</a></>;
  }
  if(history.isPending || tools.isPending)return <p role="status">{t("Сверяем сборки…","Checking edits…")}</p>;
  if(history.isError || tools.isError || !tool)
    return <p role="alert">{t("Проверьте версию и подключение FFmpeg в Daily.","Check the version and FFmpeg in Daily.")}</p>;
  if(!sources.length)return <a className="btn" href={accountPath(account.slug,"daily")+"?entry="+encodeURIComponent(entry)}>
    {t("Сначала завершите сборку в Daily","Complete the edit in Daily first")}</a>;
  const busy = history.isFetching || tools.isFetching || save.isPending;
  return <>
    <label>{t("Исходная сборка","Source edit")}
      <select disabled={busy} value={source?.job_id??""} onChange={e=>{setConsent("");choose(e.target.value);}}>
        <option value="">{t("Выберите сборку","Choose an edit")}</option>
        {sources.map(s=><option key={s.job_id} value={s.job_id}>{s.job_id} · {s.sha256.slice(0,12)}</option>)}
      </select>
    </label>
    <p>FFmpeg · AAC {kbps} kb/s · CPU · 0 USD</p>
    {source && <><code style={{overflowWrap:"anywhere"}}>SHA-256 · {source.sha256}</code>
      <label><input type="checkbox" disabled={busy} checked={consent===identity} onChange={e=>setConsent(e.target.checked?identity:"")}/>
        {t("Подтверждаю права на выбранную сборку.","I confirm rights to the selected edit.")}</label>
      <button className="hot" disabled={busy || consent!==identity} onClick={()=>{
        if(!lock.current && !busy && consent===identity){lock.current=true;save.mutate();}
      }}>{t("Сохранить граф в аккаунте","Save graph to account")}</button></>}
    {save.error && <p role="alert">{errorMessage(save.error)}</p>}
  </>;
}

// Only copy the board. A new draft never inherits a source grant, job or Review decision.
export function CopyGraph({account,pin,t}:{account:Account;pin:EditPin;t:Text}) {
  if(!pin.graph)return null;
  return <CopyBoard account={account} t={t} data={pin.graph.data} version={pin.version} kind="daily"/>;
}

export function CopyBoard({account,t,data,version,kind}:{
  account: Account; t: Text; data: Graph; version: number; kind: "daily" | "video";
}) {
  const [failed,fail] = useState(false);
  const busy = useRef(false);
  return <><button type="button" className="btn" onClick={()=>{
    if(busy.current)return;
    busy.current=true;
    try {
      const flow = kind === "video" ? videoGraph(t) : dailyGraph(t);
      flow.name += " · v"+version;
      flow.graph = {nodes:data.nodes,edges:data.edges,group:data.group};
      const next = JSON.stringify(insert(readShelf(account.id),flow));
      parseShelf(next);
      localStorage.setItem(keyFor(account.id),next);
      window.location.assign(accountPath(account.slug,"workflow-studio")+"?view=board");
    } catch { fail(true); busy.current=false; }
  }}>{t("Открыть копию в конструкторе","Open a copy in the builder")}</button>
    {failed && <p role="alert">{t("Не удалось сохранить копию в браузере.","Could not save a copy in this browser.")}</p>}</>;
}
