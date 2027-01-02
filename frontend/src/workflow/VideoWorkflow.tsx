import { useCallback, useEffect, useRef, useState } from "react";
import { useIsMutating, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import { api, ApiError } from "../api/client";
import { listenDuringLaunchRead, notifyLaunch, watchJobUpdates } from "../api/jobUpdates";
import type { Account } from "../api/types";
import { Button, ButtonLink, Card, JobStateBadge } from "../components/primitives";
import { useI18n } from "../i18n";
import { accountPath } from "../layout/AccountContext";
import { useControl } from "../layout/control";
import { useControlOrigin } from "../layout/controlVisit";
import { CopyBoard, type CheckedGraph } from "./GraphBinding";
import { words, type Graph, type Text } from "./graph";
import { MuseMaster, museDocumentKey, museRoot, museStudio, validDigest, validDoc, validMuseProvider, validUlid,
  type MuseResult } from "./MuseResult";
import { ServerIdentity, ServerProfileForm, setupKey, useConnectMuse, validServer } from "./ServerProfile";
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

const catalogKey = (account: Account) => ["video-catalog",account.id];

function useCatalog(account: Account, enabled: boolean) {
  return useQuery({queryKey:catalogKey(account), enabled, gcTime:0, retry:false,
    queryFn:async ({signal})=>{
      const c = await api<Catalog>(root(account),"GET",undefined,{signal});
      return checkedCatalog(c, account, "builder");
    }});
}

// An older client can read its pinned results without offering a newer simulator for launch.
function unsupportedMuse(c: Connection) {
  return c?.id==="muse" && c.provider==="meta-muse-mock" && c.mode==="MOCK" && c.origin===null &&
    validDigest(c.capability_sha256) && typeof c.model==="string" && /^[a-zA-Z0-9._-]{1,128}$/.test(c.model) &&
    !validConnection(c);
}

function checkedCatalog(c: Catalog, account: Account, purpose: "builder" | "history") {
  if (c?.schema !== "studio.video-catalog/1" || c.account_id !== account.id ||
      !c.connections.every(item=>validConnection(item) || (purpose==="history" && unsupportedMuse(item))) ||
      !c.workflows.every(validSummary))
    throw new Error("VIDEO_CATALOG_CHANGED");
  return purpose==="history" ? {...c, connections:c.connections.filter(validConnection)} : c;
}

function Access({t}: {t:Text}) {
  return <p role="alert">{t("Проверьте доступ и паузу в диспетчерской.","Check access and pause status in Control Center.")}</p>;
}

function matchesStudio(row: MuseResult, account: Account, c: Connection, doc: string) {
  return row.mode==="MOCK" && validMuseProvider(row) && row.account_id===account.id && row.id===doc &&
    (c.id==="muse" ? row.server===undefined : row.server?.id===c.id &&
      row.server.origin===c.origin && row.server.model===c.model);
}

function SaveError({t}: {t:Text}) {
  return <p role="alert">{t("Сохранение не подтверждено. Проверьте список версий или заново проверьте схему.",
    "Save not confirmed. Check saved versions or validate the board again.")}</p>;
}

function ExistingTest({account,connection,doc,digest,prompt,t}: {
  account:Account; connection:Connection; doc:string; digest:string; prompt:string; t:Text;
}) {
  const prior = useQuery({queryKey:["video-test",account.id,connection.capability_sha256,doc,digest],
    gcTime:0,retry:false,refetchOnMount:"always",refetchOnWindowFocus:false,refetchOnReconnect:false,
    queryFn:async({signal})=>{
      const row = await api<MuseResult & {prompt:string; version:number; sha256:string}>(
        museRoot(account.slug)+"/"+doc,"GET",undefined,{signal});
      return matchesStudio(row,account,connection,doc) && row.version===1 && row.sha256===digest &&
        row.prompt===prompt && (row.scenario==="lost" || row.scenario==="restart");
    }});
  if (prior.isFetching) return <p role="status">{t("Проверяем прежний тест…","Checking the earlier test…")}</p>;
  if (!prior.isSuccess || !prior.isFetchedAfterMount || !prior.data) return <SaveError t={t}/>;
  return <div role="alert">
    <p>{t("С таким описанием уже сохранён другой сценарий проверки. Новая схема не сохранена.",
      "A different test scenario already uses this description. The new workflow was not saved.")}</p>
    <Link className="btn" to={museStudio(account.slug,connection.id!=="muse")+"&doc="+doc}>
      {t("Открыть прежний тест в Studio","Open earlier test in Studio")}
    </Link>
  </div>;
}

function FirstModel({account,t,refresh}:Page & {refresh:()=>Promise<void>}) {
  const [step, setStep] = useState<"choose" | "server" | "back">("choose");
  const base = museRoot(account.slug);
  const connect = useConnectMuse(base, refresh);
  return <>
    <div>
      <strong>{t("Нет подключённых моделей","No models connected")}</strong>
      <p>{t("Для сохранения подключите имитацию Muse или добавьте профиль сервера. Оба варианта работают локально, без ключей и запуска модели.",
        "To save, connect the Muse simulator or add a server profile. Both use an offline test without keys or model execution.")}</p>
    </div>
    {step==="server" ? <ServerProfileForm base={base} accountId={account.id} text={t}
      refresh={refresh} cancel={()=>setStep("back")}/> : <>
      {connect.isError && <p role="alert">{connect.error instanceof ApiError && connect.error.code==="MUSE_FFMPEG_REQUIRED"
        ? t("Для локального теста нужен FFmpeg. Проверьте установку.","The offline test requires FFmpeg. Check the installation.")
        : t("Подключение не подтверждено.","Connection not confirmed.")}</p>}
      <button className="hot" disabled={connect.isPending} onClick={()=>connect.mutate()}>
        {t("Подключить имитацию Muse","Connect Muse simulator")}</button>
      <button autoFocus={step==="back"} disabled={connect.isPending} onClick={()=>setStep("server")}>
        {t("Добавить профиль сервера","Add server profile")}</button>
    </>}
  </>;
}

export function VideoBinding({account,graph,revision,flowId,t,fresh}: CheckedGraph & {account:Account}) {
  const scope = useScope(account);
  const catalog = useCatalog(account, scope.read);
  const client = useQueryClient();
  const connecting = useIsMutating({mutationKey:setupKey(museRoot(account.slug))}) > 0;
  const [fromSetup, setFromSetup] = useState(false);
  const refresh = async () => {
    setFromSetup(true);
    // The check panel can be closed and reopened while the connection is being saved.
    const filter = {queryKey:catalogKey(account), exact:true};
    await client.cancelQueries(filter);
    await client.invalidateQueries(filter);
  };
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
  if (catalog.isError) return <section className="wf-stack">
    <strong>{account.name} · {account.slug} · v{revision}</strong>
    <p role="alert">{t("Не удалось проверить модели аккаунта. Обновление списка не меняет подключения и не запускает задание.",
      "Could not verify this account’s models. Refreshing the list will not change connections or start a job.")}</p>
    <button autoFocus={fromSetup} disabled={catalog.isFetching || connecting} onClick={refresh}>
      {t("Обновить список моделей","Refresh model list")}</button>
  </section>;
  const pin = save.data;
  const conflict = save.error instanceof ApiError && save.error.status===409 &&
    save.error.code==="VIDEO_EXISTING_REHEARSAL" ? save.error.detail : null;
  const prior = conflict && conflict.account_id===account.id && conflict.flow_id===flowId &&
    conflict.revision===revision && conflict.capability_sha256===choice?.capability_sha256 &&
    typeof conflict.doc==="string" && validDoc(conflict.doc) &&
    typeof conflict.doc_sha256==="string" && validDigest(conflict.doc_sha256)
    ? {doc:conflict.doc,digest:conflict.doc_sha256} : null;
  return <section className="wf-stack">
    <strong>{account.name} · {account.slug} · v{revision}</strong>
    <p>{t("Тест на 15 секунд, 9:16. Сохранение не запускает задачу.","15-second test, 9:16. Saving does not start a job.")}</p>
    {!catalog.data?.connections.length ? <fieldset className="wf-stack wf-connect" disabled={connecting || catalog.isFetching}>
      <FirstModel account={account} t={t} refresh={refresh}/>
      {connecting && <span role="status">{t("Проверяем подключение…","Checking connection…")}</span>}
    </fieldset> : <>
      <label>{t("Подключение и модель","Connection and model")}
        <select autoFocus={fromSetup} value={choice?.capability_sha256 ?? ""} disabled={save.isPending}
          onChange={e=>{select(e.target.value); save.reset();}}>
          <option value="">{t("Выберите модель","Choose a model")}</option>
          {catalog.data.connections.map(c=><option key={c.id} value={c.capability_sha256}>{modelLabel(c)}</option>)}
        </select>
      </label>
      {choice?.origin && <ServerIdentity server={{...choice,origin:choice.origin}}/>}
      {pin && choice && pin.connection.capability_sha256===capability && pin.flow_id===flowId && pin.revision===revision
        ? <Link className="btn" to={saved(account,pin.id)}>{t("Открыть сохранённую версию","Open saved version")}</Link>
        : <button className="hot" disabled={!choice || save.isPending || catalog.isFetching} onClick={()=>{
            if (!choice || lock.current) return;
            lock.current=true;
            save.mutate(choice);
          }}>{t("Сохранить видеосхему","Save video workflow")}</button>}
    </>}
    {save.isError && (prior && choice && !catalog.isFetching ?
      <ExistingTest account={account} connection={choice} {...prior} t={t}
        prompt={normalize(graph.nodes.find(n=>n.kind==="idea")!.note)}/> : <SaveError t={t}/>)}
    <Link to={library(account)}>{t("Сохранённые видеосхемы","Saved video workflows")}</Link>
    {!!catalog.data?.connections.length && <>
      <Link to={museStudio(account.slug)}>Muse · MOCK</Link>
      <Link to={museStudio(account.slug,true)}>{t("Мой сервер · MOCK","My server · MOCK")}</Link>
    </>}
  </section>;
}

type Page = {account:Account; t:Text};
export function SavedVideo({account,id}: {account:Account; id:string|null}) {
  const origin = useControlOrigin(account);
  const t = words(useI18n().lang);
  const scope = useScope(account);
  const [params] = useSearchParams();
  const pins = params.getAll("plan");
  const invalid = params.getAll("workflow").length > 1 || (id !== null && pins.length > 0) ||
    pins.length === 1 || pins.length > 3 || pins.some(pin=>!/^[a-f0-9]{36}\.[a-f0-9]{64}$/.test(pin));
  return <main className="export-studio muse-studio video-workflows">
    <nav>
      <Link state={origin} to="/?control=1">{t("Диспетчерская","Control Center")}</Link>
      <Link state={origin} to="?view=exports">{t("Сохранённые экспорты Daily","Saved Daily exports")}</Link>
    </nav>
    <div className="export-heading">
      <h1>{t("Сохранённые видеосхемы","Saved video workflows")}</h1>
      <ButtonLink to={home(account)}>{t("В конструктор","Open builder")}</ButtonLink>
    </div>
    <div className="stack" style={{overflowWrap:"anywhere"}}>
      <strong>{account.name} · {account.slug}</strong>
      {(id !== null || pins.length > 0) && <Link state={origin} to={library(account)}>{t("Все видеосхемы","All video workflows")}</Link>}
      {scope.pending ? <p role="status">{t("Загрузка…","Loading…")}</p>
        : !scope.read ? <Access t={t}/>
        : invalid || id !== null && !validDoc(id) ? <p role="alert">{t("Некорректная ссылка.","Invalid link.")}</p>
        : id===null ? <List key={pins.join(",")} account={account} t={t} pins={pins} active={scope.active}/>
        : <Version account={account} id={id} active={scope.active} t={t}/>}
    </div>
  </main>;
}

const pinKey = (row:Summary) => row.id+"."+row.sha256;

function List({account,t,pins,active}:Page & {pins:string[]; active:boolean}) {
  const origin = useControlOrigin(account);
  const [selection, choose] = useState<string[]>([]);
  const catalog = useQuery({queryKey:["video-history",account.id], gcTime:0, retry:false,
    queryFn:async ({signal})=>{
      const c = await api<Catalog>(root(account),"GET",undefined,{signal});
      return checkedCatalog(c, account, "history");
    }});
  if (catalog.isPending || catalog.isFetching && !catalog.isFetchedAfterMount)
    return <p role="status">{t("Загрузка…","Loading…")}</p>;
  if (catalog.isError) return <Button onClick={()=>void catalog.refetch()}>{t("Обновить список","Refresh list")}</Button>;
  const {workflows,connections} = catalog.data;
  if (pins.length) {
    const rows = pins.map(pin=>workflows.find(row=>pinKey(row)===pin)).filter((row):row is Summary=>!!row);
    if (new Set(rows.map(row=>row.doc)).size !== pins.length)
      return <p role="alert">{t("Версии недоступны или относятся к одному заданию. Соберите план заново.",
        "Versions are unavailable or share a job. Select the plan again.")}</p>;
    return <section className="stack">
      <h2>{t("План выпусков","Video plan")} · MOCK</h2>
      <p>{t("Подтвердите каждый выпуск отдельно. Чтобы вернуться к плану, сохраните ссылку на эту страницу.",
        "Confirm each video separately. Bookmark this page to reopen the plan.")}</p>
      {rows.map(row=><Version key={row.id} account={account} id={row.id} pin={row} active={active} t={t}/>)}
    </section>;
  }
  if (!workflows.length) return <p>{t("Проверьте схему «Видео по тексту» в конструкторе и сохраните её с моделью.",
    "Validate a Text to video board in the builder and save it with a model.")}</p>;
  const selected = workflows.filter(row=>selection.includes(pinKey(row)));
  const docs = new Set(selected.map(row=>row.doc));
  return <>
    {workflows.length > 1 && <div className="row wrap">
      <span>{t("Выберите 2–3 разных задания","Choose 2–3 different jobs")} · {selected.length}/3</span>
      {selected.length >= 2 && selected.length===docs.size &&
        <ButtonLink state={origin} to={library(account)+selected.map(row=>"&plan="+pinKey(row)).join("")}>
          {t("Составить план","Plan videos")}</ButtonLink>}
    </div>}
    <div className="grid grid-2">{workflows.map(row=>{
      const c = connections.find(item=>item.id===row.connection_id);
      const key = pinKey(row);
      const chosen = selection.includes(key);
      const duplicate = !chosen && docs.has(row.doc);
      const label = duplicate ? t("Задание уже выбрано","Job already selected") : t("В план","Add to plan");
      return <Card key={row.id} title={row.prompt} meta={"v"+row.revision}>
        <div className="stack-sm">
          {c ? modelLabel(c) : t("Подключение недоступно","Connection unavailable")}
          <Link state={origin} to={saved(account,row.id)}>{t("Открыть версию","Open version")} · {row.sha256.slice(0,12)}</Link>
          {workflows.length > 1 && <label>
            <input type="checkbox" checked={chosen} disabled={!chosen && (!c || duplicate || selected.length>=3)}
              aria-label={label+" · "+row.prompt+" · v"+row.revision+" · "+row.sha256.slice(0,12)}
              onChange={e=>choose(e.target.checked ? [...selected.map(pinKey),key] : selection.filter(k=>k!==key))}/>
            {" "}{label}
          </label>}
        </div>
      </Card>;
    })}</div>
  </>;
}

function Version({account,id,active,t,pin}:Page & {id:string;active:boolean;pin?:Summary}) {
  const path = root(account)+"/"+id;
  const client = useQueryClient();
  const detail = useQuery({queryKey:["video-version",account.id,id],gcTime:0,retry:false,
    refetchOnWindowFocus:false,refetchOnReconnect:false,
    queryFn:async({signal})=>{
      // The GET can return an empty job after a pending write has already settled.
      // Match the document only after verifying the version, even for a different saved copy.
      const writes = client.getMutationCache().findAll({
        mutationKey:["muse",account.slug,account.id],status:"pending",
      });
      const read = async () => checked(await api<Detail>(path,"GET",undefined,{signal}),account,id);
      let peer = false;
      const mark = () => { peer = true; };
      let stop = listenDuringLaunchRead(account.id, mark);
      try {
        let d = await read();
        if (peer && !d.job_id && !signal.aborted) {
          // A different launch can invalidate the first snapshot. Once the document
          // is known, only its own launches can invalidate the confirmation reads.
          stop();
          stop = listenDuringLaunchRead(account.id, mark, d.doc);
          for (let checks = 0; peer && !d.job_id && !signal.aborted; checks++) {
            // Keep the launch form closed on a noisy channel. Offer a manual GET.
            if (checks === 2) throw new Error("Unconfirmed video launch");
            peer = false;
            d = await read();
          }
        }
        return {d, recheck: !d.job_id && writes.some(write=>write.options.mutationKey?.[3]===d.doc)};
      } finally { stop(); }
    }});
  const {refetch} = detail;
  const waitingDoc = detail.isSuccess && !detail.data.d.job_id ? detail.data.d.doc : null;
  useEffect(()=>{
    if (!waitingDoc) return;
    return watchJobUpdates(account.id,waitingDoc,()=>{
      void refetch({cancelRefetch:true});
    },"launch");
  },[account.id,waitingDoc,refetch]);
  const refresh = useCallback(async()=>{await refetch({cancelRefetch:false});},[refetch]);
  if (detail.isPending || detail.isFetching && !detail.isFetchedAfterMount)
    return <p role="status">{t("Загрузка…","Loading…")}</p>;
  if (detail.isError) return <div className="stack-sm">
    <p role="alert">{t("Не удалось проверить сохранённую версию.","Could not verify the saved version.")}</p>
    <Button disabled={detail.isFetching} onClick={refresh}>{t("Проверить статус","Check status")}</Button>
  </div>;
  const {d,recheck} = detail.data;
  if (pin && (d.sha256!==pin.sha256 || d.doc!==pin.doc || d.connection_id!==pin.connection_id ||
    d.flow_id!==pin.flow_id || d.revision!==pin.revision || d.prompt!==pin.prompt))
    return <p role="alert">{t("Версия изменилась. Откройте список заново.","Version changed. Reopen the list.")}</p>;
  const copy = <CopyBoard account={account} t={t} data={d.graph} version={d.revision} kind="video"/>;
  return <Card title={d.prompt} meta={"v"+d.revision+" · MOCK"}>
    <div className="stack">
      <strong>{modelLabel(d.connection)}</strong>
      <div>{t("Запрос · 15 секунд · 9:16 · 720p · Без списаний","Request · 15 seconds · 9:16 · 720p · No charges")}</div>
      <details><summary>{t("Версия схемы","Workflow version")}</summary><code>{d.sha256}</code></details>
      {!d.job_id && <div>{copy}</div>}
      {d.job_id ? <>
        {d.local_at && <p>{t("Запуск не раньше ","Earliest start ")}{d.local_at.replace("T"," ")} · {d.timezone}</p>}
        <VideoJobStatus account={account} t={t} d={d} follow={!pin}/>
        <div className="row wrap">
          <ButtonLink to={"/queue?"+new URLSearchParams({account:account.slug,job:d.job_id,museDoc:d.doc})}>
            {t("Открыть задание","Open job")}</ButtonLink>
          <ButtonLink to={museStudio(account.slug,d.connection_id!=="muse")+"&doc="+d.doc}>
            {t("Результат в Studio","Studio result")}</ButtonLink>
          {copy}
        </div>
      </> : !active ? <Access t={t}/> : <Launch key={d.sha256+"-"+d.timezone} t={t} d={d}
        slug={account.slug} recheck={recheck} path={path} refresh={refresh} busy={detail.isFetching} plan={!!pin}/>}
    </div>
  </Card>;
}

// A plan stays manual. On a single saved version only the verified Studio receipt drives progress.
function progressDelay(row: MuseResult, scheduledAt: string | null) {
  if (row.phase==="WAIT_RESTART" || !row.state ||
      !["QUEUED","LEASED","RUNNING","WAITING_RESOURCE","RETRY_SCHEDULED"].includes(row.state)) return false;
  if (row.state==="QUEUED" && scheduledAt) {
    const remaining = Date.parse(scheduledAt) - Date.now();
    if (!Number.isFinite(remaining)) return false;
    return Math.max(3000, Math.min(60000, remaining));
  }
  return 3000;
}

function videoJobKey(accountId: string, d: Detail) {
  return ["video-job-result",accountId,d.doc,d.job_id,d.connection_id] as const;
}

function VideoJobStatus({account,t,d,follow}:Page & {d:Detail;follow:boolean}) {
  const cache = useQueryClient();
  const read = useQuery<MuseResult>({queryKey:videoJobKey(account.id,d),gcTime:0,retry:false,
    refetchOnMount:"always",refetchOnWindowFocus:false,refetchOnReconnect:false,
    refetchIntervalInBackground:false,
    refetchInterval:q=>follow && q.state.status==="success" && q.state.data
      ? progressDelay(q.state.data,d.scheduled_at) : false,
    queryFn:async({signal})=>{
      const row = await api<MuseResult>(museRoot(account.slug)+"/"+d.doc,"GET",undefined,{signal});
      if (!row.state || row.job_id!==d.job_id || !matchesStudio(row,account,d.connection,d.doc))
        throw new Error("VIDEO_JOB_UNVERIFIED");
      return row;
    }});
  const result = read.isSuccess && read.isFetchedAfterMount ? read.data : null;
  const updating = follow && result && progressDelay(result,d.scheduled_at)!==false;
  const watch = follow && (read.isPending || !!updating);
  useEffect(()=>{
    if (!watch || !d.job_id) return;
    const filter = {queryKey:videoJobKey(account.id,d),exact:true,type:"active" as const};
    let active = true;
    const stop = watchJobUpdates(account.id,d.job_id,async ()=>{
      // Even the first in-flight receipt may predate the cancellation. A plain refetch
      // can reuse its promise when no data has arrived yet.
      await cache.cancelQueries(filter);
      if (active && document.visibilityState==="visible") await cache.refetchQueries(filter);
    });
    return ()=>{ active=false; stop(); };
  },[watch,cache,account.id,d]);
  return <div className="stack-sm" aria-live="polite">
    <div className="row wrap">
      {read.isFetching && !updating ? <span role="status">{t("Проверяем задание…","Checking job…")}</span> :
        result?.state && result.state!=="COMPLETED" ? <JobStateBadge state={result.state}/> :
        !result && <span role="alert">{t("Статус не подтверждён.","Status unverified.")}</span>}
      {updating && <small>{t("Статус обновляется автоматически","Status updates automatically")}</small>}
      <Button icon={<RefreshCw />} variant="ghost" aria-disabled={read.isFetching} aria-busy={read.isFetching}
        onKeyDown={e=>{if(e.key==="Enter" && e.repeat)e.preventDefault();}}
        onClick={()=>{if (!read.isFetching) void read.refetch({cancelRefetch:false});}}>
        {t("Обновить статус","Refresh status")}</Button>
    </div>
    {result && !read.isFetching && <MuseMaster slug={account.slug} row={result}/>}
  </div>;
}

function Launch({t,d,path,refresh,busy,plan,slug,recheck}: {
  slug:string;recheck:boolean;
  t:Text;d:Detail;path:string;refresh:()=>Promise<void>;busy:boolean;plan:boolean
}) {
  const [later,setLater] = useState(plan);
  const [at,setAt] = useState("");
  const [approved,agree] = useState(false);
  const lock = useRef(false);
  const client = useQueryClient();
  const documentKey = museDocumentKey(slug,d.account_id,d.doc);
  const pending = useIsMutating({mutationKey:documentKey,exact:true})>0;
  const run = useMutation({mutationKey:documentKey,meta:{intent:"run"},retry:false,mutationFn:async()=>{
    const timing = later ? {local_at:at,timezone:d.timezone} : {};
    await api<Detail>(path+"/run","POST",{sha256:d.sha256,confirmed:true,max_cost_micros:0,...timing});
  },onSettled:async()=>{
    notifyLaunch(d.account_id,d.doc);
    const filter = {queryKey:documentKey,exact:true};
    await client.cancelQueries(filter);
    await client.invalidateQueries(filter);
    lock.current=false;
    agree(false);
  }});
  useEffect(()=>{
    if (recheck && !pending && !busy) void refresh();
  },[recheck,pending,busy,refresh]);
  if (recheck || pending && !run.isPending) return <p role="status">
    {t("Ждём подтверждения. Повторять действие не нужно.","Waiting for confirmation. No need to retry.")}
  </p>;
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
    {!plan && <label><input type="checkbox" checked={later} disabled={disabled}
      onChange={e=>{setLater(e.target.checked);agree(false);}}/> {t("Назначить время","Schedule for later")}</label>}
    {later && <div>
      <label>{t("Время запуска","Start time")}
        <input type="datetime-local" className="input" value={at} disabled={disabled}
          onChange={e=>{setAt(e.target.value);agree(false);}}/>
      </label>
      <p>{d.timezone} · {t("Это самое раннее время старта. Загруженная очередь может задержать запуск.",
        "This is the earliest start time. A busy queue may delay the job.")}</p>
    </div>}
    <label><input type="checkbox" disabled={disabled || later && !at} checked={approved}
      onChange={e=>agree(e.target.checked)}/> {t("Подтверждаю один запуск MOCK","I confirm one MOCK run")}</label>
    <div><Button disabled={disabled || !approved || later && !at} onClick={()=>{
      if (lock.current || client.isMutating({mutationKey:documentKey,exact:true}) || !approved || later && !at) return;
      lock.current=true;
      run.mutate(undefined,{onSuccess:refresh});
    }}>{later ? t("Запланировать","Schedule run") : t("Запустить сейчас","Run now")}</Button></div>
  </div>;
}
