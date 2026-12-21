import { useMemo, useRef, useState } from "react";
import { Boxes, Camera, ChevronDown, ChevronUp, Clapperboard, Film, List, MonitorPlay, Maximize, Minimize, Activity } from "lucide-react";
import { crew, visible, type Id, type Draft, type Text } from "./graph";
import { storyboard, example } from "./director";
import { useStudio } from "./context";
import { sampleTrace, traceMatches } from "../../src/layout/sampleTrace";
import "./navigator.css";

export function Navigator({d,t,chosen,jump}:{d:Draft;t:Text;chosen:Id;jump:(id:Id)=>void}) {
  const {flow,f,a,en,edit} = useStudio();
  const members=visible(d), all=crew(t);
  const scope="nav/1/"+a.id+"/"+d.uid;
  const [tab,set]=useState(()=>{try{return sessionStorage.getItem(scope)||"";}catch{return "";}});
  const [index,select]=useState(0);
  const [height,resize]=useState(202);
  const [full,expand]=useState(false);
  const top=useRef<HTMLButtonElement>(null);
  const cinematic=members.includes("art") || members.includes("scene");
  const demo = useMemo(()=>storyboard(example(en?"en":"ru")),[en]);
  const plan=d.direction ?? demo, scene=plan.shots[index]!;
  const jobs = f.jobs?.filter(j=>j.account_id===a.id);
  const tabs=[
    ["map","Workflow",Boxes],["story",t("Раскадровка","Storyboard"),Clapperboard],
    ["time",t("Таймлайн","Timeline"),Film],["preview",t("Просмотр","Preview"),MonitorPlay],
    ["run",t("Исполнение","Execution"),Activity],["log",t("Журнал","Logs"),List],
  ] as const;
  function change(id:string){
    set(id); if(!id) expand(false);
    try {sessionStorage.setItem(scope,id);} catch { /* temporary */ }
  }
  const concept = cinematic && ["story","time","preview"].includes(tab);
  const style = new URLSearchParams(location.search).get("bar");
  const selected=members.includes(chosen)?chosen:members[0]!;
  return <section className={"kd-navigator"+(full?" wide":"")} aria-label="Production Navigator"
    onKeyDown={e=>{if(e.key==="Escape"){if(full) expand(false);else change("");top.current?.focus();}}}>
    <div className="kd-tools" data-variation={style==="hop"?"hop":style==="notch"?"notch":"pill"}>
      <button ref={top} aria-label={t("Панель кадров","Production panel")} aria-expanded={!!tab}
        onClick={()=>change(tab?"":"map")}>{tab?<ChevronDown/>:<ChevronUp/>}</button>
      <div>{tabs.map(([id,label,Icon])=> !cinematic && (id==="story"||id==="time") ? null :
        <button key={id} title={label} aria-label={label} aria-pressed={tab===id} onClick={()=>change(id)}>
          <Icon/><span>{label}</span></button>)}</div>
      {tab && <button aria-pressed={full} aria-label={t("На весь экран","Full screen")} onClick={()=>expand(!full)}>{full?<Minimize/>:<Maximize/>}</button>}
    </div>
    {tab && <div className="kd-stage" style={{height:full?"auto":height}}>
      {!full && <input type="range" min="135" max="360" step="5" aria-label={t("Высота панели","Panel height")}
        value={height} onChange={e=>resize(Number(e.target.value))}/>}
      {tab==="map" && <>
        <div className="kd-strip">{members.map((id,i)=><button key={id} onClick={()=>jump(id)}
          aria-pressed={selected===id}>{i+1} · {all[id].node}</button>)}</div>
        <button onClick={()=>edit(selected)}>{all[selected].title} · {t("Настройки","Settings")}</button>
      </>}
      {concept && <>
        <div className="kd-strip">
          <small>{d.direction?t("План","Plan"):"DEMO · "+t("Пример, не сохранён","Unsaved example")}</small>
          {plan.shots.map((s,i)=><button key={s.id} aria-pressed={index===i} onClick={()=>{
            select(i);jump(tab==="time" && members.includes("edit")?"edit":members.includes("art")?"art":"scene");
          }}>{tab==="time" ? (i*5)+"–"+(i*5+5)+" s" : "0"+(i+1)} · {s.frame}</button>)}
        </div>
        <div className="kd-scene">
          <svg viewBox="0 0 180 104" role="img" aria-label={t("Условная схема сверху","Illustrative overhead diagram")}>
            <defs><pattern id="grid" width="12" height="12" patternUnits="userSpaceOnUse"><path d="M12 0H0V12" stroke="#424754" fill="none"/></pattern></defs>
            <rect width="180" height="104" fill="url(#grid)"/>
            <rect x="61" y="12" width="93" height="29" rx="5" fill="#303542" stroke="#737986"/>
            <path d="M36 86L80 12L142 52Z" fill="#ff580021" stroke="#ff854c"/>
            <g stroke="#11131b"><circle cx="69" cy="48" r="10" fill="#a8c8ed"/><circle cx="124" cy="26" r="6" fill="#ff854c"/></g>
            <path d={scene.camera.endsWith("right")?"M36 86H118":scene.camera.endsWith("in")?"M36 86L80 49":""} stroke="#ff854c" strokeWidth="2" strokeDasharray="4 3"/>
            <circle cx="36" cy="86" r="6" fill="#e8eaed"/>
          </svg>
          <div><strong><Camera/> {scene.scene} · {scene.camera.replace("camera.","")}</strong>
            <p>{scene.action} · {plan.light}</p>
            <p>① {plan.actor||"—"} · ② {plan.object||"—"} · {scene.dialogue}</p>
            <small>{t("Схема условная. Оптика, высота и дистанция не заданы. 3D Previz и итоговый рендер не подключены.",
              "Illustrative layout. Lens, height and distance unspecified. 3D Previz and final render unavailable.")}</small>
          </div>
        </div>
      </>}
      {tab==="preview" && <div>{t("Сохранённые версии","Saved versions")} · {flow.versions.length} · {t("Привязки к мастеру нет","No master binding")}
        {flow.versions.map(v=><p key={v.time}>{new Date(v.time).toLocaleString()} · {v.draft.name} · {v.draft.direction?.shots[index]?.frame ?? "—"}</p>)}</div>}
      {tab==="run" && <div>{t("Очередь аккаунта, связь с черновиком не подтверждена","Account queue, no confirmed draft mapping")} · {a.slug}
        {jobs?.length ? jobs.map(j=><p key={j.id}>{j.stage} · {j.state}</p>) : <p>{t("Нет событий","No events")}</p>}</div>}
      {tab==="log" && <div>{flow.versions.length ? flow.versions.map(v=><p key={v.time}>{new Date(v.time).toLocaleString()} · {v.kind} · {v.issues.join(", ") || "—"}</p>) : t("Нет сохранённых проверок","No saved checks")}</div>}
    </div>}
  </section>;
}

// Read-only fixture view. No storage, mutation hooks or implicit fallback to a newer version.
export function Replay({params}:{params:URLSearchParams}) {
  const en=params.get("lang")==="en", t:Text=(ru,enText)=>en?enText:ru;
  if (!traceMatches(Object.fromEntries(params)) || Object.keys(sampleTrace).some(k=>params.getAll(k).length!==1))
    return <p role="alert">{t("Запись недоступна","Record unavailable")}</p>;
  const list:Id[]=["script","art","video","edit","review"];
  return <div className="lab"><section className="kd-replay">
    <small>DEMO · {t("История · только чтение","History · read only")}</small>
    <h1>{sampleTrace.slug} · {sampleTrace.workflow_id} / {sampleTrace.version_id}</h1>
    <p>{sampleTrace.run_id} · {sampleTrace.node_id}</p>
    <div className="kd-strip">{list.map((k,i)=><span key={k} aria-current={k===sampleTrace.node_id?"step":undefined}>
      {crew(t)[k].node} · {i<2?"✓":i===2?"FAILED":"—"}</span>)}</div>
    <p>{t("Генератор недоступен. Черновик и очередь не изменились.","Generator unavailable. Draft and queue unchanged.")}</p>
    <button onClick={()=>history.back()}>← {t("Назад","Back")}</button>
  </section></div>
}
