import { useEffect, useMemo, useRef, useState } from "react";
import { FolderSync, RefreshCw, Maximize2 } from "lucide-react";
import { api } from "../api/client";
import type { Message } from "./types";
import type { Reel } from "./reels";

type Language = "ru" | "en";
export interface StudioImport {
  root:string;
  plans: {name:string;id:string}[];
  apply?: (title:string,note:string,ratio:"16:9"|"9:16"|"1:1",duration:number)=>void;
}
interface SourceRow {
  id:string;version:number;name:string;label:string|null;tags:string;category:string|null;
  roles:string[];available:boolean;cover:string|null;video:string|null;
  seconds:number;width:number|null;height:number|null;link:string;
}
interface Pack {
  folders:string[]; issues:{path:string;reason:string}[];
  items:SourceRow[];
  job:null|{state:string;pending:boolean;at:string;counts:Record<string,number>|null};
}
interface Attachment {
  name:string;role:string;digest:string;poster?:string;preview?:string;text?:string;width?:number;height?:number;seconds?:number;
}
interface Edit {
  text:string;label:string;category:string;tags?:string;attribution?:string;plans:string[];language:string;role:string;link:string;note:string;
}
interface Detail {
  files: Attachment[]; path:string; version:number; edits:number;edit: Edit|null;
}
const countNames = {
  new:["Новые","New"],changed:["Изменены","Updated"],unchanged:["Без изменений","Unchanged"],
  duplicates:["Повторы файлов","Shared files"],renamed:["Переименованы","Moved"],missing:["Отсутствуют","Missing"],
  pending:["Отложены","Pending"],errors:["Ошибки","Errors"],prepared:["Обработано медиа","Media prepared"]
} as const;
function labels(lang:Language) {
  return (a:string,b:string)=>lang==="ru"?a:b;
}
function asReel(row:SourceRow,root:string,v=row.version):Reel {
  const title=row.label||row.name;
  const category=row.category || (row.roles.includes("design")?"UI":row.roles.includes("prompt")?"Prompt":"Media");
  const url=root+"/"+row.id+"/"+v+"/asset/";
  return {id:"set-"+row.id, origin:"REFERENCE_ONLY",publicDisplay:false,landing_approved:false,
    title:{ru:title,en:title},category:{ru:category,en:category}, seconds:row.seconds,
    ratio:(row.width??0)>(row.height??0)?"wide":(row.width??0)<(row.height??0)?"portrait":"square",
    poster:row.cover?url+row.cover+"/poster":undefined,preview:row.video?url+row.video+"/preview":undefined};
}
export function usePromptSets(studio?:StudioImport) {
  const root=studio?.root;
  const [data,set]=useState<Pack>();
  const [error,fail]=useState(false);
  const [busy,wait]=useState(false);
  const [epoch,update]=useState(0);
  const reload=()=>update(x=>x+1);
  useEffect(()=>{
    if(!root)return;
    const c=new AbortController();
    let timer:number|undefined;
    function read(){
      api<Pack>(root!,"GET",undefined,{signal:c.signal}).then(d=>{
        if(c.signal.aborted)return;
        set(d);fail(false);wait(false);
        if(d.job?.pending)timer=window.setTimeout(read,1800);
      }).catch(()=>{if(!c.signal.aborted){fail(true);wait(false)}});
    }
    read();
    return ()=>{c.abort();clearTimeout(timer)};
  },[root,epoch]);
  const rows=useMemo(()=>root&&data?data.items.map(row=>asReel(row,root)):[],[data,root]);
  async function refresh(){
    if(!root||busy||data?.job?.pending)return;
    wait(true);
    try{await api(root+"/refresh","POST",{});reload()}
    catch{fail(true);wait(false)}
  }
  return {rows, data, error, busy, reload, refresh};
}
export function FolderUpdate({state, t}:{state:ReturnType<typeof usePromptSets>;t:Message}){
  const {data,error,busy}=state;
  if(error)return <p role="alert">{t("Источник недоступен.","Source unavailable.")} <button type="button" onClick={state.reload}>{t("Проверить ещё раз","Retry")}</button></p>;
  if(!data?.folders.length)return null;
  const job=data.job;
  const counts=job?.counts;
  return <section className="kp-folder">
    <div><FolderSync aria-hidden/><strong>{data.folders.join(" · ")}</strong>
      <small>{data.items.length} {t("наборов","sets")} · {job ? new Date(job.at).toLocaleString() : "—"}</small>
      <button type="button" disabled={busy||job?.pending} onClick={state.refresh}>
        <RefreshCw aria-hidden/>{job?.pending||busy?t("Обновление…","Refreshing…"):t("Обновить папку","Refresh folder")}
      </button></div>
    <div role="status">{job?.pending?t("В очереди CPU. Материалы останутся доступны.","CPU queue. Current items remain available."):
      job?.state!=="COMPLETED"?t("Обновление не завершено. Проверьте очередь.","Update incomplete. Check the queue."):
      counts&&Object.entries(countNames).map(([id,[ru,en]])=><small key={id}>{t(ru,en)} <b>{counts[id]}</b></small>)}</div>
    {!!data.issues.length&&<details><summary>{t("Требуют внимания","Need attention")} · {data.issues.length}</summary>
      {data.issues.map((v,i)=><p key={i}>{v.path} · {v.reason}</p>)}</details>}
  </section>;
}

function ArchivedClip({url,label,stop}:{url:string;label:string;stop:()=>void}){
  const media=useRef<HTMLVideoElement>(null);
  useEffect(()=>{
    const v=media.current;
    if(!v)return;
    const observer=new IntersectionObserver(([entry])=>{if(!entry?.isIntersecting)v.pause()});
    const hide=()=>{if(document.hidden)v.pause()};
    observer.observe(v);
    document.addEventListener("visibilitychange",hide);
    return ()=>{v.pause();observer.disconnect();document.removeEventListener("visibilitychange",hide)};
  },[url]);
  return <video ref={media} aria-label={label} controls playsInline muted preload="none"
    src={url+"/preview"} poster={url+"/poster"} onPlay={stop}/>;
}

export function SetDetail({row,studio,lang,stop,reload}:{row:SourceRow;studio:StudioImport;lang:Language;stop:()=>void;reload:()=>void}){
  const [version,choose]=useState(row.version);
  const [revision,select]=useState(0);
  const [detail,show]=useState<Detail>();
  const [message,tell]=useState("");
  const [saving,wait]=useState(false);
  const t=labels(lang);
  const base=studio.root+"/"+row.id+"/"+version;
  const [config,edit]=useState<Edit>();
  const [note,direct]=useState("");
  const [zoom,open]=useState("");
  const [vars,fill]=useState<Record<string,string>>({});
  useEffect(()=>{
    const c=new AbortController();
    show(undefined);edit(undefined);fill({});tell("");
    api<Detail>(base+(revision?"?edit="+revision:""),"GET",undefined,{signal:c.signal}).then(d=>{
      if(c.signal.aborted)return;
      const text=d.files.find(f=>f.role==="prompt")?.text||"";
      const draft=d.edit??{text,label:"",category:"",role:"unknown",link:"unknown",note:"",plans:[],language:"original"};
      show(d);edit(draft);direct("");
    }).catch(()=>{if(!c.signal.aborted)tell("unavailable")});
    return ()=>c.abort();
  },[base,revision]);
  if(!config||!detail)return <p role="status">{message?t("Версия недоступна. Проверьте сохранённую копию.","Revision unavailable. Check the stored copy."):t("Открываю набор…","Opening set…")}</p>;
  const images=detail.files.filter(f=>f.role==="image");
  const clips=detail.files.filter(f=>f.role==="video");
  const prompts=detail.files.filter(x=>x.role==="prompt");
  const prompt=prompts[0]?.text;
  const video=clips[0];
  const visual=video??images[0];
  const label=config.label||row.name;
  const seconds=video?.seconds??row.seconds;
  const source=(file:Attachment)=>base+"/asset/"+file.digest;
  const historical=version!==row.version;
  const variables=Array.from(new Set(config.text.match(/{{(?:product|character|location|style|camera|ratio)}}/g)??[]));
  const result=config.text.replace(/{{(?:product|character|location|style|camera|ratio)}}/g,k=>vars[k]?.trim()||k);
  const roleOptions={unknown:t("Уточнить роль","Unassigned"),storyboard:t("Раскадровка","Storyboard"),referenceImage:t("Референс","Reference image"),
    startFrame:t("Первый кадр","Start frame"),endFrame:t("Последний кадр","End frame"),character:t("Персонаж","Character"),
    product:t("Продукт","Product"),environment:t("Локация","Environment"),style:t("Стиль","Style")};
  const linkOk=config.link==="consistent"&&detail.edit?.link==="consistent"&&prompts.length===1&&clips.length<=1;
  const excerpt=note.trim()||result.trim();
  const valid=linkOk&&!!studio.apply&&!!excerpt&&excerpt.length<=1000&&!excerpt.includes("{{");
  return <div className="kp-detail">
    <div className="kp-version">
      <select aria-label={t("Версия источника","Source revision")} disabled={saving} value={version} onChange={e=>{stop();choose(+e.target.value);select(0)}}>
        {Array.from({length:row.version},(_,i)=><option key={i} value={row.version-i}>{t("Источник","Source")} · v{row.version-i}</option>)}
      </select>
      <small>{video?video.width+" × "+video.height:t("Без видео","No video")} · {t("Права неизвестны","Rights unknown")}</small>
    </div>
    {!row.available&&<p role="status">{t("Оригинал недоступен. Показана сохранённая копия.","Source offline. Showing stored copy.")}</p>}
    {historical&&visual&&<div>{video?<ArchivedClip key={source(video)} url={source(video)} label={label} stop={stop}/>:null}
      <small>{t("Выше — последняя версия. Здесь — выбранная.","Latest version above. Selected version here.")}</small></div>}
    {clips.slice(1).map(f=><a key={f.name} target="_blank" rel="noreferrer" href={source(f)+"/preview"}>{f.name}</a>)}
    {config.note&&<p className="kp-note">{config.note}</p>}
    {!linkOk&&<p className="kp-alert">{config.link==="conflict"?t("Материалы расходятся. Сначала проверьте связь.","Mismatch. Review the association first."):
      !prompt?t("Нет исходного промпта.","Missing original prompt."):t("Проверьте связь и сохраните её в адаптации.","Review the association and save it under Adaptation.")}</p>}
    {images.map(f=><button type="button" className="kp-board" key={f.name} onClick={()=>{stop();open(source(f)+"/poster")}}>
      <img src={source(f)+"/poster"} alt={f.name}/><span><Maximize2/>{images.length===1?roleOptions[config.role as keyof typeof roleOptions]:f.name}</span></button>)}
    {zoom&&<dialog className="kp-zoom" ref={node=>{if(node&&!node.open)node.showModal()}} onClose={()=>open("")}>
      <button type="button" onClick={e=>e.currentTarget.closest("dialog")?.close()}>{t("Закрыть","Close")} ×</button>
      <img alt={label} src={zoom}/></dialog>}
    {detail.files.filter(f=>f.text).map(f=><details key={f.name}><summary>{f.role==="prompt"?t("Исходный промпт","Original prompt"):
      f.role==="design"?t("Дизайн-бриф","Design brief"):f.name}</summary><pre>{f.text}</pre></details>)}
    <details><summary>{t("Состав и происхождение","Files and origin")}</summary><p>{detail.path}</p>
      {detail.files.map(f=><p key={f.name}>{f.name} · {f.role} · {f.digest.slice(0,12)}</p>)}
      {config.attribution&&<pre>{config.attribution}</pre>}
      <p>{t("Автор и модель не подтверждены. Совпадение сюжета не подтверждает способ генерации.","Author and model unverified. Similar content cannot establish how it was generated.")}</p></details>
    <details><summary>{t("Адаптация и связи","Adaptation and links")} · {detail.edits}</summary>
    <fieldset disabled={saving}>
      {detail.edits>0&&<select aria-label={t("Версия адаптации","Adaptation version")} value={revision||detail.edits} onChange={e=>select(+e.target.value)}>
        {Array.from({length:detail.edits},(_,i)=><option key={i} value={detail.edits-i}>{t("Адаптация","Adaptation")} · v{detail.edits-i}</option>)}
      </select>}
      <label>{t("Название","Name")}<input value={config.label} maxLength={100} onChange={e=>edit({...config,label:e.target.value})}/></label>
      <label>{t("Категория","Category")}<input value={config.category} maxLength={70} onChange={e=>edit({...config,category:e.target.value})}/></label>
      <label>{t("Теги","Tags")}<input value={config.tags||""} maxLength={300} onChange={e=>edit({...config,tags:e.target.value})}/></label>
      <label>{t("Автор, источник и условия использования · для справки","Author, source and usage terms · notes only")}
        <textarea value={config.attribution||""} rows={2} maxLength={500} onChange={e=>edit({...config,attribution:e.target.value})}/></label>
      {images.length===1&&<label>{t("Роль изображения","Image role")}<select value={config.role} onChange={e=>edit({...config,role:e.target.value})}>
        {Object.entries(roleOptions).map(([key,title])=><option key={key} value={key}>{title}</option>)}</select></label>}
      <label>{t("Связь по содержанию","Content match")}<select value={config.link} onChange={e=>edit({...config,link:e.target.value})}>
        <option value="unknown">{t("Не проверено","Unverified")}</option><option value="consistent">{t("Сюжет совпадает","Content matches")}</option>
        <option value="conflict">{t("Есть расхождение","Mismatch")}</option></select></label>
      {prompts.length===1&&<>
        <label>{t("Язык адаптации","Adaptation language")}<select value={config.language} onChange={e=>edit({...config,language:e.target.value})}>
          <option value="original">{t("Оригинал","Original")}</option><option value="ru">RU</option><option value="en">EN</option></select></label>
        <label>{t("Редактируемая копия","Editable copy")}<textarea value={config.text} rows={7} maxLength={32000} onChange={e=>{edit({...config,text:e.target.value});direct("")}}/></label>
        <small>{t("Переменные в тексте","Text variables")} · {"{{product}} {{character}} {{location}} {{style}} {{camera}} {{ratio}}"}</small>
        {variables.map(k=><label key={k}>{k}<input value={vars[k]||""} onChange={e=>{fill({...vars,[k]:e.target.value});direct("")}}/></label>)}
        {variables.length>0&&<pre>{result}</pre>}
      </>}
      {!!studio.plans.length&&<label>{t("Связанные раскадровки","Linked storyboards")}<select multiple value={config.plans}
        onChange={e=>edit({...config,plans:Array.from(e.target.selectedOptions,x=>x.value)})}>{studio.plans.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select></label>}
      <button type="button" disabled={config.text.length>32000} onClick={async()=>{
        wait(true);
        try{
          const next=await api<{version:number}>(base+"/adapt","POST",{...config,expected:detail.edits});
          show({...detail,edits:next.version,edit:config});select(0);reload();
          tell(t("Сохранена адаптация","Saved adaptation")+" · v"+next.version);
        }catch{tell(t("Не сохранено. Проверьте версию.","Not saved. Check the revision."))}finally{wait(false)}
      }}>{t("Сохранить версию","Save version")}</button>
    </fieldset></details>
    <span role="status">{message}</span>
    {linkOk&&<details><summary>{t("Использовать основу","Use as a starting point")}</summary>
      <p>{t("Нужны герой или объект, действие и проверка прав. В черновик перейдёт только показанная заметка. Модель и запуск не назначены.","Choose a subject and action, then review rights. Only the displayed note goes into the draft. No model or run assigned.")}</p>
      <label>{t("Заметка для одного кадра · до 1000 знаков","Single shot note · up to 1000 characters")}
        <textarea rows={5} maxLength={1000} value={note} placeholder={result.length<=1000?result:t("Выберите фрагмент или напишите свой текст","Choose an excerpt or write your own note")} onChange={e=>direct(e.target.value)}/></label>
      {result.length>1000&&<button type="button" onClick={()=>direct(result.split(/(?<=\.)\s/)[0]!.slice(0,1000))}>{t("Взять начало для правки","Edit opening excerpt")}</button>}
      <button className="kr-use" type="button" disabled={!valid} onClick={()=>studio.apply?.(label,excerpt,
        video?.width&&video.height?(video.width>video.height?"16:9":video.width===video.height?"1:1":"9:16"):"16:9",Math.min(60,Math.max(1,Math.round(seconds||5))))}>
        {t("Создать черновик ShotPlan","Create ShotPlan draft")}</button>
      {!studio.apply&&<p>{t("Сначала откройте пустую раскадровку.","Open a blank storyboard first.")}</p>}
    </details>}
  </div>;
}
