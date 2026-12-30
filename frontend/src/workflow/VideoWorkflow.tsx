import { useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api, ApiError } from "../api/client";
import type { Account } from "../api/types";
import { Button, ButtonLink, Card } from "../components/primitives";
import { useI18n } from "../i18n";
import { accountPath } from "../layout/AccountContext";
import { useControl } from "../layout/control";
import { CopyBoard, type CheckedGraph } from "./GraphBinding";
import { words, type Graph, type Text } from "./graph";
import { museStudio, validDigest, validDoc, validUlid } from "./MuseResult";
import { validServer } from "./ServerProfile";
import "./export.css";

type Connection = {
  id: string; provider: string; model: string; origin: string | null;
  capability_sha256: string; mode: "MOCK";
};
type Summary = {
  id: string; sha256: string; flow_id: string; revision: number;
  connection_id: string; prompt: string; doc: string;
};
type Catalog = {
  schema: string; account_id: string; timezone: string;
  connections: Connection[]; workflows: Summary[];
};
type Detail = Summary & {
  account_id: string; timezone: string; graph: Graph & {flow_id: string; revision: number};
  connection: Connection; job_id: string | null; scheduled_at: string | null; local_at: string | null;
};

const root = (a: Account) => "/api/accounts/" + encodeURIComponent(a.slug) + "/studio/video-workflows";
const home = (a: Account) => accountPath(a.slug, "workflow-studio");
const library = (a: Account) => home(a) + "?view=video";
const saved = (a: Account, key: string) => library(a) + "&workflow=" + key;
const modelLabel = (c: Connection) => c.model + " · " + (c.origin ?? "Muse");
const normalize = (s: string) => s.trim().split(/\s+/).join(" ");

function validConnection(c: Connection) {
  return c?.mode === "MOCK" && validDigest(c.capability_sha256) && (c.id === "muse"
    ? c.provider === "meta-muse-mock" && c.origin === null && c.model === "muse-video-2.0"
    : c.provider === "server-video-mock" && c.origin !== null && validServer({...c, origin:c.origin}));
}

function validSummary(s: Summary) {
  return validDoc(s?.id) && validDigest(s.sha256) && validDoc(s.doc) &&
    Number.isSafeInteger(s.revision) && s.revision > 0 && typeof s.prompt === "string" && !!s.prompt.trim();
}

function checked(d: Detail, account: Account, id: string) {
  const idea = d?.graph?.nodes?.find(n => n.kind === "idea");
  if (!validSummary(d) || d.account_id !== account.id || d.id !== id ||
      !validConnection(d.connection) || d.connection_id !== d.connection.id ||
      !idea || normalize(idea.note) !== d.prompt || d.flow_id !== d.graph.flow_id ||
      d.revision !== d.graph.revision || !d.timezone ||
      !(d.job_id === null || validUlid(d.job_id)) ||
      !(d.local_at === null && d.scheduled_at === null || d.job_id && d.local_at && d.scheduled_at))
    throw new Error("VIDEO_WORKFLOW_CHANGED");
  return d;
}

function useScope(account: Account) {
  const control = useControl();
  const profile = control.data?.items.get(account.slug);
  const read = !control.isError && profile?.permissions.read === true;
  return {pending: control.isPending, read,
    active: read && !control.data?.paused && profile?.status === "ACTIVE" && account.status === "ACTIVE"};
}

function useCatalog(account: Account, enabled: boolean) {
  return useQuery({queryKey:["video-catalog",account.id], enabled, gcTime:0, retry:false,
    queryFn:async ({signal})=>{
      const c = await api<Catalog>(root(account),"GET",undefined,{signal});
      if (c?.schema !== "studio.video-catalog/1" || c.account_id !== account.id ||
          !c.connections.every(validConnection) || !c.workflows.every(validSummary))
        throw new Error("VIDEO_CATALOG_CHANGED");
      return c;
    }});
}

function Access({t}: {t:Text}) {
  return <p role="alert">{t("Проверьте доступ и паузу в диспетчерской.","Check access and pause status in Control Center.")}</p>;
}

export function VideoBinding({account,graph,revision,flowId,t,fresh}: CheckedGraph & {account:Account}) {
  const scope = useScope(account);
  const catalog = useCatalog(account, scope.read);
  const [capability, select] = useState("");
  const choice = catalog.data?.connections.find(c=>c.capability_sha256 === capability);
  const lock = useRef(false);
  const save = useMutation({retry:false, mutationFn:async (c:Connection)=>{
    if (!fresh()) throw new Error("VIDEO_BOARD_CHANGED");
    const pin = {graph:{...graph,flow_id:flowId,revision},connection_id:c.id,capability_sha256:c.capability_sha256};
    const d = await api<Detail>(root(account),"POST",pin);
    if (!fresh() || d.flow_id !== flowId || d.revision !== revision || d.connection_id !== c.id ||
        d.connection.capability_sha256 !== c.capability_sha256 ||
        d.prompt !== normalize(graph.nodes.find(n=>n.kind==="idea")!.note)) throw new Error("VIDEO_SAVE_CHANGED");
    return checked(d,account,d.id);
  },onSettled:()=>{lock.current=false;}});
  if (scope.pending || scope.read && catalog.isPending) return <p role="status">{t("Загрузка…","Loading…")}</p>;
  if (!scope.active) return <Access t={t}/>;
  if (catalog.isError) return <button onClick={()=>void catalog.refetch()}>{t("Обновить список моделей","Refresh model list")}</button>;
  const pin = save.data;
  return <section className="wf-stack">
    <strong>{account.name} · {account.slug} · v{revision}</strong>
    <p>{t("Тест на 15 секунд, 9:16. Сохранение не запускает задачу.","15-second test, 9:16. Saving does not start a job.")}</p>
    {!!catalog.data?.connections.length && <>
      <label>{t("Подключение и модель","Connection and model")}
        <select value={choice?.capability_sha256 ?? ""} disabled={save.isPending}
          onChange={e=>{select(e.target.value); save.reset();}}>
          <option value="">{t("Выберите модель","Choose a model")}</option>
          {catalog.data.connections.map(c=><option key={c.id} value={c.capability_sha256}>{modelLabel(c)}</option>)}
        </select>
      </label>
      {pin && choice && pin.connection.capability_sha256===capability && pin.flow_id===flowId && pin.revision===revision
        ? <Link className="btn" to={saved(account,pin.id)}>{t("Открыть сохранённую версию","Open saved version")}</Link>
        : <button className="hot" disabled={!choice || save.isPending || catalog.isFetching} onClick={()=>{
            if (!choice || lock.current) return;
            lock.current=true;
            save.mutate(choice);
          }}>{t("Сохранить видеосхему","Save video workflow")}</button>}
    </>}
    {save.isError && <p role="alert">{t("Сохранение не подтверждено. Проверьте список версий или заново проверьте схему.",
      "Save not confirmed. Check saved versions or validate the board again.")}</p>}
    <Link to={library(account)}>{t("Сохранённые видеосхемы","Saved video workflows")}</Link>
    <Link to={museStudio(account.slug)}>{t("Подключить Muse · MOCK","Connect Muse · MOCK")}</Link>
    <Link to={museStudio(account.slug,true)}>{t("Мой сервер · MOCK","My server · MOCK")}</Link>
  </section>;
}

type Page = {account:Account; t:Text};
export function SavedVideo({account,id}: {account:Account; id:string|null}) {
  const t = words(useI18n().lang);
  const scope = useScope(account);
  return <main className="export-studio muse-studio">
    <div className="export-heading">
      <h1>{t("Сохранённые видеосхемы","Saved video workflows")}</h1>
      <ButtonLink to={home(account)}>{t("В конструктор","Open builder")}</ButtonLink>
    </div>
    <div className="stack" style={{overflowWrap:"anywhere"}}>
      <strong>{account.name} · {account.slug}</strong>
      {id !== null && <Link to={library(account)}>{t("Все видеосхемы","All video workflows")}</Link>}
      {scope.pending ? <p role="status">{t("Загрузка…","Loading…")}</p>
        : !scope.read ? <Access t={t}/>
        : id===null ? <List account={account} t={t}/>
        : !validDoc(id) ? <p role="alert">{t("Некорректная ссылка.","Invalid link.")}</p>
        : <Version account={account} id={id} active={scope.active} t={t}/>}
    </div>
  </main>;
}

function List({account,t}:Page) {
  const catalog = useCatalog(account,true);
  if (catalog.isPending) return <p role="status">{t("Загрузка…","Loading…")}</p>;
  if (catalog.isError) return <Button onClick={()=>void catalog.refetch()}>{t("Обновить список","Refresh list")}</Button>;
  const {workflows,connections} = catalog.data;
  if (!workflows.length) return <p>{t("Проверьте схему «Видео по тексту» в конструкторе и сохраните её с моделью.",
    "Validate a Text to video board in the builder and save it with a model.")}</p>;
  return <div className="grid grid-2">{workflows.map(row=>{
    const c = connections.find(item=>item.id===row.connection_id);
    return <Card key={row.id} title={row.prompt} meta={"v"+row.revision}>
      <div className="stack-sm">
        {c ? modelLabel(c) : t("Подключение недоступно","Connection unavailable")}
        <Link to={saved(account,row.id)}>{t("Открыть версию","Open version")} · {row.sha256.slice(0,12)}</Link>
      </div>
    </Card>;
  })}</div>;
}

function Version({account,id,active,t}:Page & {id:string;active:boolean}) {
  const path = root(account)+"/"+id;
  const detail = useQuery({queryKey:["video-version",account.id,id],gcTime:0,retry:false,
    refetchOnWindowFocus:false,refetchOnReconnect:false,
    queryFn:async({signal})=>checked(await api<Detail>(path,"GET",undefined,{signal}),account,id)});
  const refresh = async()=>{await detail.refetch();};
  if (detail.isPending) return <p role="status">{t("Загрузка…","Loading…")}</p>;
  if (detail.isError) return <div className="stack-sm">
    <p role="alert">{t("Не удалось проверить сохранённую версию.","Could not verify the saved version.")}</p>
    <Button disabled={detail.isFetching} onClick={refresh}>{t("Проверить статус","Check status")}</Button>
  </div>;
  const d = detail.data;
  return <Card title={d.prompt} meta={"v"+d.revision+" · MOCK"}>
    <div className="stack">
      <strong>{modelLabel(d.connection)}</strong>
      <div>{t("15 секунд · 9:16 · 720p · Без списаний","15 seconds · 9:16 · 720p · No charges")}</div>
      <details><summary>{t("Версия схемы","Workflow version")}</summary><code>{d.sha256}</code></details>
      <div><CopyBoard account={account} t={t} data={d.graph} version={d.revision} kind="video"/></div>
      {d.job_id ? <>
        {d.local_at && <p>{t("Запуск не раньше ","Earliest start ")}{d.local_at.replace("T"," ")} · {d.timezone}</p>}
        <div className="row wrap">
          <ButtonLink to={"/queue?"+new URLSearchParams({account:account.slug,job:d.job_id,museDoc:d.doc})}>
            {t("Открыть задание","Open job")}</ButtonLink>
          <ButtonLink to={museStudio(account.slug,d.connection_id!=="muse")+"&doc="+d.doc}>
            {t("Результат в Studio","Studio result")}</ButtonLink>
        </div>
      </> : !active ? <Access t={t}/> : <Launch key={d.sha256+"-"+d.timezone} t={t} d={d}
        path={path} refresh={refresh} busy={detail.isFetching}/>}
    </div>
  </Card>;
}

function Launch({t,d,path,refresh,busy}: {t:Text;d:Detail;path:string;refresh:()=>Promise<void>;busy:boolean}) {
  const [later,setLater] = useState(false);
  const [at,setAt] = useState("");
  const [approved,agree] = useState(false);
  const lock = useRef(false);
  const run = useMutation({retry:false,mutationFn:async()=>{
    const timing = later ? {local_at:at,timezone:d.timezone} : {};
    await api<Detail>(path+"/run","POST",{sha256:d.sha256,confirmed:true,max_cost_micros:0,...timing});
  },onSuccess:refresh,onSettled:()=>{lock.current=false; agree(false);}});
  if (run.isError) return <div className="stack-sm">
    <p role="alert">{run.error instanceof ApiError && run.error.status===422 ?
      t("Проверьте будущую дату и время в часовом поясе профиля.","Check the future date and time in the profile timezone.") :
      t("Запуск не подтверждён. Проверьте сохранённое задание.","Start not confirmed. Check the saved job.")}</p>
    <Button disabled={busy} onClick={async()=>{await refresh(); run.reset();}}>{t("Проверить статус","Check status")}</Button>
  </div>;
  const disabled = busy || run.isPending;
  return <div className="stack">
    <p>{t("Оставьте приложение открытым. При совпадении подключения, модели и текста откроется прежнее задание.",
      "Keep the app open. The same connection, model and prompt reuse the existing job.")}</p>
    <label><input type="checkbox" checked={later} disabled={disabled}
      onChange={e=>{setLater(e.target.checked);agree(false);}}/> {t("Назначить время","Schedule for later")}</label>
    {later && <div>
      <label>{t("Время запуска","Start time")}
        <input type="datetime-local" className="input" value={at} disabled={disabled}
          onChange={e=>{setAt(e.target.value);agree(false);}}/>
      </label>
      <p>{d.timezone}</p>
    </div>}
    <label><input type="checkbox" disabled={disabled || later && !at} checked={approved}
      onChange={e=>agree(e.target.checked)}/> {t("Подтверждаю один запуск MOCK","I confirm one MOCK run")}</label>
    <div><Button disabled={disabled || !approved || later && !at} onClick={()=>{
      if (lock.current || !approved || later && !at) return;
      lock.current=true;
      run.mutate();
    }}>{later ? t("Запланировать","Schedule run") : t("Запустить сейчас","Run now")}</Button></div>
  </div>;
}
