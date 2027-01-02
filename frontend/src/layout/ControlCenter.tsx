import { useCallback, useEffect, useLayoutEffect, useRef, useState, type MouseEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { rememberControl, useControlVisit } from "./controlVisit";
import { Link, useLocation } from "react-router-dom";
import { Boxes, ChevronRight, CircleAlert, Film, LayoutGrid, ListFilter, RotateCcw, Search, Table2 } from "lucide-react";
import { ApiError } from "../api/client";
import { keys as queryKeys } from "../api/hooks";
import type { Account } from "../api/types";
import { DestinationResults, type PreviewSelection } from "../components/DestinationResults";
import { useI18n } from "../i18n";
import { useCurrentAccount, accountPath } from "./AccountContext";
import { controlLabel, controlStages } from "./controlStages";
import { type ControlItem, useControl } from "./control";
import { ControlStory, hasStory } from "./ControlStory";
import "./control.css";

function clock(at: string | null, zone: string | null, locale: string) {
  if (!at || !zone) return "—";
  try { return new Date(at).toLocaleString(locale, {timeZone: zone, dateStyle:"short", timeStyle:"short"}) + " · " + zone; }
  catch { return "—"; }
}
const job = (r:ControlItem) => r.errors[0] ?? r.jobs[0];
type Panel = { slug: string; kind: "details"; accountId?: string; jobId?: string } | { slug: string; kind: "videos"; accountId: string };

// Keep the viewer's lifetime inside the open row. Filtering it out or changing
// accounts must stop the player, even if the cached results are still fresh.
function Videos({ account }: { account: Account }) {
  const [selection, select] = useState<PreviewSelection | null>(null);
  return <DestinationResults compact account={account} selection={selection} select={select} />;
}

export function ControlCenter() {
  const {lang,locale,t} = useI18n(), ru = lang === "ru";
  const l = (a:string,b:string) => ru ? a : b;
  const { accounts, accountsStatus } = useCurrentAccount();
  const { key: source } = useLocation();
  const visit = useControlVisit();
  const view = useControl();
  const [mode,show] = useState<number>();
  const [filter,search] = useState("");
  const [group,by] = useState(0);
  const [attention,only] = useState(false);
  const [reverse,flip] = useState(false);
  const [panel,expand] = useState<Panel | null>(null);
  const panelButton = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    // Keep the toggle and start of its panel in view, even on the last row.
    // Never scroll on a snapshot refresh.
    if (panel && !(panel.kind==="details" && panel.jobId)) panelButton.current?.scrollIntoView({block:"nearest"});
  }, [panel]);
  const [picked,pick] = useState<string[]>([]);
  const [plan,preview] = useState("");
  const [review,check] = useState(false);
  const retryButton = useRef<HTMLButtonElement>(null);
  const searchBox = useRef<HTMLInputElement>(null);
  const restoreFocus = useRef(false);
  const listOffset = useRef(0);
  const listNode = useRef<HTMLDivElement>(null);
  const returnLink = useRef<HTMLAnchorElement>(null);
  const pendingReturn = useRef(visit);
  const [restored, setRestored] = useState(false);
  const client = useQueryClient();
  const refresh = view.refetch;
  const [taskChecked, setTaskChecked] = useState(false);

  // A quick Back may still see a fresh cache. Recheck both the permissions
  // and the identity before automatically opening any account details.
  useEffect(() => {
    const saved = pendingReturn.current;
    if (!saved?.jobId) return;
    let active = true;
    void Promise.all([
      refresh({cancelRefetch:false}),
      client.refetchQueries({queryKey:queryKeys.accounts, exact:true}, {cancelRefetch:false}),
    ]).then(([snapshot])=>{
      if (!active || !snapshot.isSuccess || !snapshot.data.items.get(saved.slug)?.permissions.read) return;
      const profiles = client.getQueryState<Account[]>(queryKeys.accounts);
      if (profiles?.status==="success" && profiles.fetchStatus==="idle" &&
        profiles.data?.some(a=>a.slug===saved.slug && a.id===saved.accountId)) setTaskChecked(true);
    });
    return ()=>{ active=false; };
  }, [client,refresh]);

  useLayoutEffect(() => {
    const saved = pendingReturn.current;
    if (!saved || view.isPending || view.isFetching || accountsStatus === "pending") return;
    if (saved.jobId && (!taskChecked || !view.isFetchedAfterMount)) return;
    pendingReturn.current = undefined;
    const row = view.data?.items.get(saved.slug);
    if (view.isError || accountsStatus !== "success" ||
        !row?.permissions.read ||
        !accounts.some(a => a.slug === saved.slug && a.id === saved.accountId)) return;
    // Do not overwrite input if the user moved on while a snapshot was loading.
    if (document.activeElement !== document.body && document.activeElement?.id !== "main") return;
    show(saved.mode);
    search(saved.filter);
    by(saved.group);
    only(saved.attention);
    flip(saved.reverse);
    if (saved.jobId && [...row.errors,...row.jobs].some(j=>j.job_id===saved.jobId)) {
      expand({kind:"details",slug:saved.slug,accountId:saved.accountId,jobId:saved.jobId});
    }
    setRestored(true);
  }, [view.isPending, view.isError, view.isFetching, view.isFetchedAfterMount, view.data, accountsStatus, accounts, taskChecked]);

  useLayoutEffect(() => {
    if (!restored || !visit) return;
    if (listNode.current) listNode.current.scrollTop = visit.offset;
    const frame = requestAnimationFrame(() => {
      if (document.activeElement !== document.body && document.activeElement?.id !== "main") return;
      const link = returnLink.current ?? searchBox.current;
      link?.focus({preventScroll:true});
      link?.scrollIntoView({block:"nearest"});
    });
    return () => cancelAnimationFrame(frame);
  }, [restored, visit]);

  // The keyed views detach before the browser drops focus. Move it only if
  // the disappearing view still owned it, including after a delayed retry.
  const regionRef = useCallback((region: HTMLElement | null) => {
    if (!region) return;
    if (restoreFocus.current && document.activeElement === document.body) {
      (retryButton.current ?? searchBox.current)?.focus();
    }
    return () => { restoreFocus.current = region.contains(document.activeElement); };
  }, []);
  const rowsRef = useCallback((list: HTMLDivElement | null) => {
    listNode.current = list;
    if (!list) return;
    list.scrollTop = listOffset.current;
    return () => { listOffset.current = list.scrollTop; listNode.current = null; };
  }, []);
  useEffect(() => {
    // A replacement snapshot can have different membership and permissions.
    if (!view.isError && accountsStatus !== "error") return;
    expand(null);
    pick([]);
    preview("");
    check(false);
  }, [view.isError, accountsStatus]);

  const title = l("Диспетчерская","Control center");
  if (!view.data || view.isError) {
    const busy = view.fetchStatus !== "idle";
    if (!view.isFetched && !view.isPaused) return <p role="status">
      {l("Загружаем аккаунты…","Loading accounts…")} <Link to="/accounts">{t.nav.items.accounts}</Link>
    </p>;
    const error = view.error instanceof ApiError ? view.error : null;
    const hint = view.isPaused ? l("Ждём подключения к сети.", "Waiting for a network connection.")
      : busy ? l("Загружаем список аккаунтов заново…", "Reloading the account list…")
      : error?.status === 401 || error?.status === 403 ? l("Проверьте права доступа и повторите попытку.", "Check your access and try again.")
      : error?.status === 0 ? l("Нет связи с сервером. Проверьте подключение и повторите попытку.", "Can't reach the server. Check your connection and try again.")
      : error?.offline ? l("Сервер временно не может вернуть список аккаунтов. Повторите попытку позже.", "The account list is temporarily unavailable. Try again shortly.")
      : l("Не удалось получить полный список аккаунтов. Загрузите его заново.", "The full account list couldn't be loaded. Try again.");
    return <section key="recovery" ref={regionRef} className="kd-control kd-recovery" aria-label={title}>
      <div role={busy ? "status" : "alert"}>
        <h2><CircleAlert aria-hidden size={20}/>{l("Диспетчерская недоступна", "Monitor unavailable")}</h2>
        <small>{hint}</small>
      </div>
      <div className="kd-views">
        <button ref={retryButton} type="button" aria-disabled={busy}
          onKeyDown={e=>{ if (e.key==="Enter" && e.repeat) e.preventDefault(); }}
          onClick={()=>{ if (!busy) void view.refetch({cancelRefetch:false}); }}><RotateCcw aria-hidden size={16}/>{t.common.tryAgain}</button>
        <Link to="/accounts">{t.nav.items.accounts}<ChevronRight aria-hidden size={15}/></Link>
      </div>
    </section>;
  }
  const { items, checked, paused } = view.data;
  const layout = mode ?? (items.size >= 40 ? 1 : 0);
  function remember(e:MouseEvent<HTMLAnchorElement>, account?:Account, jobId?:string) {
    if (!account || e.defaultPrevented || e.button !== 0 || e.ctrlKey || e.metaKey || e.altKey || e.shiftKey) return;
    rememberControl({source, accountId:account.id, slug:account.slug, filter, group, reverse, attention,
      mode:layout, offset:listNode.current?.scrollTop ?? 0, jobId});
  }
  // A successful control snapshot does not validate identities from a failed account refresh.
  const profiles = new Map((accountsStatus === "success" ? accounts : []).map(a=>[a.slug,a]));
  const labels = [l("Аккаунт","Account"),l("Ниша","Niche"),l("Платформа","Platform"),"Workflow",l("Статус","Status")];
  // Cancelling a tick does not disable its profile or cancel the other slot.
  const cancelledSlot = (r:ControlItem) => r.enabled && r.slots.some(s=>s.state==="CANCELLED");
  const needsAttention = (r:ControlItem) => r.errors.length>0 || cancelledSlot(r);
  const slotNotice = l("Daily · слот отменён","Daily · slot cancelled");
  const state = (r:ControlItem) => {
    if (paused || r.status === "PAUSED") return l("Пауза","Paused");
    if (r.errors.length) return l("Внимание","Attention");
    const current = job(r);
    return current ? controlLabel(t.enums.jobState, current.state) :
      cancelledSlot(r) ? slotNotice : r.enabled ? l("По графику","Scheduled") : l("Без расписания","Unscheduled");
  };
  const keys = (r:ControlItem) => [r.name,profiles.get(r.slug)?.niche,r.social_profiles.map(p=>p.platform).sort().join(" + "),r.workflow_id,state(r)];
  const key = (r:ControlItem) => keys(r)[group] || "—";
  const all = [...items.values()];
  const term = filter.trim().toLowerCase();
  const rows = all.filter(r => {
    if (attention && !needsAttention(r)) return false;
    if (!term) return true;
    const terms = [...r.errors, ...r.jobs, ...controlStages(r, t.enums)].flatMap(j => [j.stage, j.state]);
    return [...keys(r), r.slug, ...terms].join(" ").toLowerCase().includes(term);
  }).sort((a,b)=>
    (key(a).localeCompare(key(b),locale) || a.name.localeCompare(b.name,locale))*(reverse?-1:1));
  const selected = picked.flatMap(id=>items.has(id)?[items.get(id)!]:[]);
  const actions = [l("Назначить процесс","Assign workflow"),l("Расписание","Schedule"),l("Пауза","Pause"),l("Возобновить","Resume")];
  const metric = (r:ControlItem,n:number|null) => n != null && r.currency ? n + " " + r.currency : "—";
  const ops = l("Слоты / мастера / доставки","Slots / masters / deliveries");
  const money = l("Расходы / остаток","Spent / remaining");
  const when = l("Следующий запуск Daily","Next Daily start");
  const unknown = l("Нет данных","Unknown");
  const modeNames = [l("Карточки","Cards"),l("Таблица","Table"),l("Монитор","Monitor")];
  return <section key="accounts" ref={regionRef} className="kd-control" aria-label={title}>
    <header>
      <div><h2>{l("Производственные аккаунты","Production accounts")} · {items.size}</h2>
      <small>{l("Снимок","Snapshot")} {new Date(checked).toLocaleTimeString(locale)} · {paused ? l("Общая пауза","Factory paused") : l("Только чтение","Read only")}</small></div>
      <div className="kd-views">{[LayoutGrid,Table2,Boxes].map((Icon,i)=>
        <button key={i} aria-pressed={layout===i} onClick={()=>show(i)}><Icon size={16}/>{modeNames[i]}</button>)}</div>
    </header>
    <div className="kd-filters">
      <label><Search size={16}/><input ref={searchBox} aria-label={l("Поиск профиля","Search profiles")} value={filter}
        onChange={e=>search(e.target.value)} placeholder={l("Имя, ниша или этап","Name, niche or stage")}/></label>
      <select aria-label={l("Группировка","Group by")} value={group} onChange={e=>by(+e.target.value)}>
        {labels.map((v,i)=><option value={i} key={i}>{v}</option>)}</select>
      <button aria-pressed={reverse} onClick={()=>flip(!reverse)} aria-label={l("Изменить порядок","Reverse order")}>{reverse?"↓":"↑"}</button>
      <button aria-pressed={attention} onClick={()=>only(!attention)}><ListFilter size={16}/>{l("Внимание","Attention")} · {all.filter(needsAttention).length}</button>
    </div>
    {selected.length>0 && <fieldset><legend>{l("Проверить изменения","Preview changes")} · {selected.length}</legend>
      <select aria-label={l("Действие","Action")} value={plan} onChange={e=>{preview(e.target.value);check(false);}}>
        <option value="">—</option>{actions.map(a=><option key={a}>{a}</option>)}</select>
      <button disabled={!plan} onClick={()=>check(true)}>{l("Проверить права","Check permissions")}</button>
      <button onClick={()=>{pick([]);check(false);}}>{l("Сбросить","Clear")}</button>
      <p>{l("Предварительная проверка. Ничего не изменится.","Preview only. No changes will be made.")}</p>
      {selected.map(r=><small key={r.slug}>{r.name} · {state(r)} → {plan || "—"} {review &&
        (r.permissions.bulk ? l("· нет команды","· command unavailable") : l("· нет разрешения","· denied"))}</small>)}
    </fieldset>}
    <small>{ops} · {l("Слоты — настройки Daily. Проверьте их статус в карточке. Прочерк означает отсутствие данных.","Slots count configured Daily times. Check their status in the account details. A dash means unknown.")}</small>
    <div ref={rowsRef} className={"kd-rows layout"+layout}>
    {rows.length===0 && <p>{l("Нет подходящих профилей","No matching profiles")}</p>}
    {rows.map((r,i)=>{
      const account=profiles.get(r.slug), current=job(r);
      const active=panel?.kind==="details" && panel.slug===r.slug && panel.accountId===account?.id;
      const bound=hasStory(r);
      const showing=panel?.kind==="videos" && panel.slug===r.slug && panel.accountId===account?.id;
      const detailsId="control-details-"+r.slug;
      const videosId="control-videos-"+r.slug;
      const videosLabel=l("Готовые видео","Ready videos");
      const checklist=selected.includes(r);
      const stages=controlStages(r, t.enums);
      const showState = r.errors.length > 0 || paused || r.status==="PAUSED";
      const platform=r.social_profiles.map(p=>p.platform+" ×"+p.count+" "+p.kind).join(" · ");
      return <div key={r.slug} className="kd-group">
        {group>0 && (!i||key(rows[i-1]!)!==key(r)) && <h3>{key(r)}</h3>}
        <article className={needsAttention(r) ? "has-error" : ""}>
          <div className="kd-line">
            <input type="checkbox" checked={checklist} aria-label={r.name} onChange={()=>{
              pick(checklist?picked.filter(x=>x!==r.slug):[...picked,r.slug]);check(false);
            }}/>
            <button type="button" ref={active ? panelButton : null}
              aria-expanded={active} aria-controls={active ? detailsId : undefined}
              onKeyDown={e=>{if(active && e.key==="Escape") expand(null);}}
              onClick={()=>expand(active ? null : {kind:"details",slug:r.slug,accountId:account?.id})}>
              <div>{r.name}<small>{account?.niche||r.slug}</small></div><ChevronRight size={14}/></button>
            <div className="kd-state">{state(r)}
              {cancelledSlot(r) && (current || showState) && <small>{slotNotice}</small>}
              {layout!==2 && <small>{current ? controlLabel(t.enums.pipeline, current.stage) : "—"}
                {current && showState && " · " + controlLabel(t.enums.jobState, current.state)}</small>}
            </div>
            {layout===2 ? <div className="kd-chain">{stages.length?stages.map(j=>
              <span key={j.job_id}>{j.stage}<small>{j.state}</small></span>):<small>{l("Нет событий","No events")}</small>}</div> :
              <div>{bound ? "Daily · v"+r.version_id : (r.workflow_id || "Daily")+" · "+(r.version_id ?? "—")}<small>{platform || l("Нет сведений о каналах","Channels unknown")}</small></div>}
            <div title={ops}><small>{ops}</small>{r.daily_goal} / {r.masters_ready ?? "—"} / {r.confirmed_deliveries ?? "—"}</div>
            <div><small>{when}</small>{clock(r.next_run_at,r.timezone,locale)}</div>
          </div>
          {r.permissions.read && <div className="kd-views">
            <Link aria-label={"Workflow Studio · "+r.name} to={accountPath(r.slug,"workflow-studio")+"?view=exports"}
              ref={visit?.slug === r.slug && !visit.jobId && visit.accountId === account?.id ? returnLink : undefined}
              state={account ? {controlSource:source} : undefined}
              onClick={e=>remember(e,account)}>
              Workflow Studio <ChevronRight size={14}/>
            </Link>
            {account && <button type="button" ref={showing ? panelButton : null}
              aria-label={videosLabel+" · "+r.name}
              aria-expanded={showing} aria-controls={showing ? videosId : undefined}
              onKeyDown={e=>{if(showing && e.key==="Escape") expand(null);}}
              onClick={()=>expand(showing ? null : {kind:"videos",slug:r.slug,accountId:account.id})}>
              <Film size={15} aria-hidden/>{videosLabel}
            </button>}
          </div>}
          {showing && account && r.permissions.read && <div id={videosId} className="kd-videos"
            onKeyDown={e=>{
              if(e.key==="Escape" && !e.defaultPrevented && !document.fullscreenElement) {
                e.preventDefault();
                panelButton.current?.focus();
                expand(null);
              }
            }}>
            <Videos key={account.id} account={account} />
          </div>}
          {active && <div id={detailsId} className="kd-inspect" onKeyDown={e=>{
            if(e.key==="Escape" && !e.defaultPrevented) {
              e.preventDefault();
              panelButton.current?.focus();
              expand(null);
            }
          }}>
            {bound && account && r.permissions.read
              ? <ControlStory account={account} row={r} t={l} />
              : <strong>{r.name} · {r.workflow_id || r.version_id != null || r.workflow_sha256
                ? l("Не удалось проверить схему Daily","Daily workflow not verified")
                : l("Нет закреплённой схемы Daily","No bound Daily workflow")}</strong>}
            <p>{money} · {r.currency && (r.spend != null || r.budget_remaining != null)
              ? metric(r,r.spend)+" / "+metric(r,r.budget_remaining) : unknown}</p>
            <small>{platform || "—"} · {l("Заявленные каналы и MOCK не подтверждают доставку.","Declared channels and MOCK do not confirm delivery.")}</small>
            {r.slots.map(s=><small key={s.slot}>Daily {s.time} · {s.state ? controlLabel(t.enums.jobState,s.state) : unknown}</small>)}
            {stages.map(j=><Link className="kd-task" key={j.job_id}
              ref={visit?.slug===r.slug && visit.accountId===account?.id && visit.jobId===j.job_id ? returnLink : undefined}
              onClick={e=>remember(e,account,j.job_id)}
              to={"/queue?"+new URLSearchParams({account:r.slug,job:j.job_id})}>{j.stage} · {j.state} · {j.job_id}</Link>)}
            <small>{l("Выберите выпуск и версию экспорта в Workflow Studio.","Choose an entry and an export version in Workflow Studio.")}</small>
            <div className="kd-views">{(["overview","daily","review"] as const).map(s=>
              <Link key={s} to={accountPath(r.slug,s)}>{t.nav.items[s]}</Link>)}</div>
          </div>}
        </article>
      </div>;
    })}
    </div>
  </section>;
}
