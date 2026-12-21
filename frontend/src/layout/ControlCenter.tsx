import { sampleTrace } from "./sampleTrace";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Boxes, ChevronRight, LayoutGrid, ListFilter, Search, Table2 } from "lucide-react";
import { useI18n } from "../i18n";
import { useCurrentAccount, accountPath } from "./AccountContext";
import { type ControlItem, useControl } from "./control";
import "./control.css";

function clock(at: string | null, zone: string | null, locale: string) {
  if (!at || !zone) return "—";
  try { return new Date(at).toLocaleString(locale, {timeZone: zone, dateStyle:"short", timeStyle:"short"}) + " · " + zone; }
  catch { return "—"; }
}
const job = (r:ControlItem) => r.errors[0] ?? r.jobs[0];
export function ControlCenter() {
  const {lang,locale,t} = useI18n(), ru = lang === "ru";
  const l = (a:string,b:string) => ru ? a : b;
  const { accounts } = useCurrentAccount();
  const view = useControl();
  const [mode,show] = useState<number>();
  const [filter,search] = useState("");
  const [group,by] = useState(0);
  const [attention,only] = useState(false);
  const [reverse,flip] = useState(false);
  const [detail,expand] = useState("");
  const [picked,pick] = useState<string[]>([]);
  const [plan,preview] = useState("");
  const [review,check] = useState(false);
  if (!view.data || view.isError) return <p role="status">{view.isPending ? "…" :
    l("Диспетчерская недоступна. Открыть ", "Monitor unavailable. Open ")}
    <Link to="/accounts">{t.nav.items.accounts}</Link></p>;
  const { items, checked, paused } = view.data;
  const layout = mode ?? (items.size >= 40 ? 1 : 0);
  const names = new Map(accounts.map(a=>[a.slug,a.niche]));
  const labels = [l("Аккаунт","Account"),l("Ниша","Niche"),l("Платформа","Platform"),"Workflow",l("Статус","Status")];
  const state = (r:ControlItem) => r.errors.length ? l("Внимание","Attention") :
    job(r)?.state ?? (paused || r.status === "PAUSED" ? l("Пауза","Paused") :
      r.enabled ? l("По графику","Scheduled") : l("Без расписания","Unscheduled"));
  const keys = (r:ControlItem) => [r.name,names.get(r.slug),r.social_profiles.map(p=>p.platform).sort().join(" + "),r.workflow_id,state(r)];
  const key = (r:ControlItem) => keys(r)[group] || "—";
  const all = [...items.values()];
  const rows = all.filter(r => (!attention || r.errors.length) && [...keys(r),r.slug,job(r)?.stage].join(" ")
    .toLowerCase().includes(filter.trim().toLowerCase())).sort((a,b)=>
    (key(a).localeCompare(key(b),locale) || a.name.localeCompare(b.name,locale))*(reverse?-1:1));
  const selected = picked.flatMap(id=>items.has(id)?[items.get(id)!]:[]);
  const actions = [l("Назначить процесс","Assign workflow"),l("Расписание","Schedule"),l("Пауза","Pause"),l("Возобновить","Resume")];
  const metric = (r:ControlItem,n:number|null) => n != null && r.currency ? n + " " + r.currency : "—";
  const ops = l("Слоты / мастера / доставки","Slots / masters / deliveries");
  const money = l("Расходы / остаток","Spent / remaining");
  const when = l("Следующий запуск","Next start");
  const unknown = l("Нет данных","Unknown");
  const modeNames = [l("Карточки","Cards"),l("Таблица","Table"),l("Монитор","Monitor")];
  return <section className="kd-control" aria-label={l("Диспетчерская","Control center")}>
    <header>
      <div><h2>{l("Производственные аккаунты","Production accounts")} · {items.size}</h2>
      <small>{l("Снимок","Snapshot")} {new Date(checked).toLocaleTimeString(locale)} · {paused ? l("Общая пауза","Factory paused") : l("Только чтение","Read only")}</small></div>
      <div className="kd-views">{[LayoutGrid,Table2,Boxes].map((Icon,i)=>
        <button key={i} aria-pressed={layout===i} onClick={()=>show(i)}><Icon size={16}/>{modeNames[i]}</button>)}</div>
    </header>
    {new URLSearchParams(location.search).get("replay")==="demo" &&
      <a href={"/Team-Studio.html?"+new URLSearchParams({...sampleTrace,lang,replay:"demo"})}>
        DEMO · {sampleTrace.slug} · {sampleTrace.workflow_id} / {sampleTrace.version_id} → {sampleTrace.run_id} · {sampleTrace.node_id} · FAILED
      </a>}
    <div className="kd-filters">
      <label><Search size={16}/><input aria-label={l("Поиск профиля","Search profiles")} value={filter}
        onChange={e=>search(e.target.value)} placeholder={l("Имя, ниша или этап","Name, niche or stage")}/></label>
      <select aria-label={l("Группировка","Group by")} value={group} onChange={e=>by(+e.target.value)}>
        {labels.map((v,i)=><option value={i} key={i}>{v}</option>)}</select>
      <button onClick={()=>flip(!reverse)} aria-label={l("Изменить порядок","Reverse order")}>{reverse?"↓":"↑"}</button>
      <button aria-pressed={attention} onClick={()=>only(!attention)}><ListFilter size={16}/>{l("Внимание","Attention")} · {all.filter(r=>r.errors.length).length}</button>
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
    <small>{ops} · {l("Слоты означают включённые сеансы Daily. Прочерк означает отсутствие данных.","Slots count enabled Daily times. A dash means unknown.")}</small>
    <div className={"kd-rows layout"+layout}>
    {rows.length===0 && <p>{l("Нет подходящих профилей","No matching profiles")}</p>}
    {rows.map((r,i)=>{
      const active=detail===r.slug, current=job(r);
      const checklist=selected.includes(r);
      const stages=[...r.errors,...r.jobs];
      const platform=r.social_profiles.map(p=>p.platform+" ×"+p.count+" "+p.kind).join(" · ");
      return <div key={r.slug} className="kd-group">
        {group>0 && (!i||key(rows[i-1]!)!==key(r)) && <h3>{key(r)}</h3>}
        <article className={r.errors.length ? "has-error" : ""}>
          <div className="kd-line">
            <input type="checkbox" checked={checklist} aria-label={r.name} onChange={()=>{
              pick(checklist?picked.filter(x=>x!==r.slug):[...picked,r.slug]);check(false);
            }}/>
            <button aria-expanded={active} onClick={()=>expand(active?"":r.slug)}>
              <div>{r.name}<small>{names.get(r.slug)||r.slug}</small></div><ChevronRight size={14}/></button>
            <div className="kd-state">{state(r)}<small>{current?.stage || "—"}</small></div>
            {layout===2 ? <div className="kd-chain">{stages.length?stages.map(j=>
              <span key={j.job_id}>{j.stage}<small>{j.state}</small></span>):<small>{l("Нет событий","No events")}</small>}</div> :
              <div>{r.workflow_id || "Daily"} · {r.version_id ?? "—"}<small>{platform || l("Нет сведений о каналах","Channels unknown")}</small></div>}
            <div title={ops}><small>{ops}</small>{r.daily_goal} / {r.masters_ready ?? "—"} / {r.confirmed_deliveries ?? "—"}</div>
            <div><small>{when}</small>{clock(r.next_run_at,r.timezone,locale)}</div>
          </div>
          {active && <div className="kd-inspect">
            <strong>{r.slug} · {r.workflow_id ?? unknown} / {r.version_id ?? "—"}</strong>
            <p>{money} · {metric(r,r.spend)} / {metric(r,r.budget_remaining)}</p>
            <small>{platform || "—"} · {l("Заявленные каналы и MOCK не подтверждают доставку.","Declared channels and MOCK do not confirm delivery.")}</small>
            <p>{l("Модели и инструменты","Models and tools")} · {unknown}</p>
            {r.slots.map(s=><small key={s.slot}>Daily {s.time} · {s.state ?? unknown}</small>)}
            {stages.map(j=><Link className="kd-task" key={j.job_id} to={"/queue?"+new URLSearchParams({account:r.slug,job:j.job_id})}>{j.stage} · {j.state} · {j.job_id}</Link>)}
            <small>{l("Нет подтверждённой трассы до узла. Доступны исходные разделы.","No verified node trace. Open the source sections.")}</small>
            <div className="kd-views">{(["overview","daily","review"] as const).map(s=>
              <Link key={s} to={accountPath(r.slug,s)}>{t.nav.items[s]}</Link>)}</div>
          </div>}
        </article>
      </div>;
    })}
    </div>
  </section>;
}
