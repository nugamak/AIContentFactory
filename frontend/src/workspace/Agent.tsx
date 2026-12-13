import { useEffect, useRef, useState } from "react";
import { ArrowRight, Clapperboard, Paperclip, Sparkles } from "lucide-react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "../api/client";
import { shot, type Compiled, type Plan, type Revision } from "../creative/types";
import { accountPath } from "../layout/AccountContext";
import { useLocalCopy } from "../pages/socialTools";
import { socialPath } from "../pages/socialTypes";
import { ErrorState } from "../components/states";
import { useI18n } from "../i18n";
import { useLibrary } from "./library";
import { DailyScriptProposal } from "../pages/DailyScriptProposal";

type Saved = Revision<Compiled>;
const libraryPath=(slug:string)=>"/api/accounts/"+encodeURIComponent(slug)+"/creative-library";

export function Assignment({slug,project}:{slug:string;project:{id:string;version:number}}) {
  const t=useLocalCopy(), root=socialPath(slug)+"/daily", cache=useQueryClient();
  const url=accountPath(slug,"daily");
  const [day,setDay]=useState(""), [result,setResult]=useState(""), [error,setError]=useState("");
  const [busy,setBusy]=useState(false), lock=useRef(false);
  const daily=useQuery({queryKey:["workspace-profile",slug],retry:false,
    queryFn:({signal})=>api<{timezone:string;profile:unknown}>(root,"GET",undefined,{signal})});
  const stored=useQuery({queryKey:["workspace-plan",slug,project.id,project.version],retry:false,
    queryFn:({signal})=>api<Saved>(libraryPath(slug)+"/documents/plan/"+encodeURIComponent(project.id)+"?version="+project.version,"GET",undefined,{signal})});
  if (daily.isError || stored.isError) return <ErrorState error={daily.error??stored.error} onRetry={()=>{void daily.refetch();void stored.refetch();}}/>;
  if (!daily.data||!stored.data) return <p role="status">{t("Загружаю версию…","Loading revision…")}</p>;
  const {timezone,profile}=daily.data, {payload,id,version}=stored.data;
  const name=payload.document.plan.name;
  if (result) return <div className="desk-assignment">
    <p role="status">{t("Задание готово","Assignment ready")} · {name} · v{version} · {day}</p>
    <Link to={url+"?entry="+encodeURIComponent(result)}>{t("Открыть задание Daily","Open Daily assignment")} <ArrowRight aria-hidden/></Link>
    <p>{t("Хотите другие реплики? Qwen3 8B предложит вариант на русском для трёх сцен с вымышленным героем. Локальная GPU, расходы API — 0. Исходная версия останется без изменений.",
      "Want different lines? Qwen3 8B can draft Russian dialogue for three scenes with one fictional character. Local GPU, zero API cost. Your original revision stays intact.")}</p>
    <DailyScriptProposal root={root+"/entries/"+encodeURIComponent(result)} slug={slug}/>
  </div>;
  if (profile || payload.document.duration_s!==15) return <div>
    <p>{profile?t("У аккаунта есть расписание. Для него выберите выпуск в Daily. Я не менял настройки.","This account has a profile. Choose the episode in Daily. Settings are unchanged."):
      t("Для Daily нужна версия ровно на 15 секунд.","Daily requires a 15-second revision.")}</p>
    <Link to={url}>{t("Перейти в Daily","Go to Daily")}</Link></div>;
  async function assign(){
    if(lock.current||!day)return;
    lock.current=true;setBusy(true);setError("");
    try {
      const row=await api<{id:string}>(root+"/assignment","POST",{day,timezone,confirmed:true,
        plan_id:id,plan_version:version,plan_sha256:payload.sha256});
      setResult(row.id);
      void cache.invalidateQueries({queryKey:["social-daily",slug]});
    } catch (e) {
      setError(e instanceof ApiError && e.code==="DAILY_DAY_ALREADY_PINNED"
        ? t("На эту дату уже есть другой выпуск. Выберите свободную дату.","That date already has another episode. Choose a free day.")
        : t("Проверьте права, версию и расписание в Daily. При потере связи повторите с той же датой.","Check rights, version and schedule in Daily. If disconnected, retry the same date."));
      void daily.refetch();
    } finally {lock.current=false;setBusy(false);}
  }
  return <div className="desk-assignment">
    <strong>{name} · v{version}</strong>
    <p>{t("Одно задание на дату. Без расписания, генерации и публикации. Расход API — 0.","One assignment per date. No schedule, generation or publishing. API cost is zero.")}</p>
    <label>{t("Дата задания","Production date")} · {timezone}
      <input className="input" type="date" disabled={busy} value={day} onChange={e=>{setDay(e.target.value);setError("");}}/></label>
    <button className="btn btn--primary" disabled={!day||busy} onClick={()=>void assign()}>{t("Подтвердить задание Daily","Confirm Daily assignment")}</button>
    {error&&<p role="alert">{error}</p>}
  </div>;
}

export function Agent({slug,preset}:{slug:string;preset:string|null}) {
  const {lang}=useI18n(), t=useLocalCopy(), library=useLibrary(slug), cache=useQueryClient();
  const examples=[
    t("Утренняя чашка чая","A morning cup of tea"),
    t("Распаковка камеры","Unboxing a camera"),
    t("Лёгкий завтрак","A quick breakfast"),
  ];
  const [brief,setBrief]=useState(preset==="short"?examples[0]!:"");
  const [project,setProject]=useState(""),[actor,setActor]=useState("");
  const [draft,setDraft]=useState<Plan|null>(null),[saved,setSaved]=useState<Saved|null>(null);
  const [source,setSource]=useState("clips"),[error,setError]=useState(""),[busy,setBusy]=useState(false);
  const lock=useRef(false), file=useRef<HTMLInputElement>(null), id=useRef("");
  const lastPreset = useRef(preset);
  useEffect(() => {
    if (lastPreset.current !== preset && preset === "short" && !draft && !project) {
      setBrief(value => value || t("Утренняя чашка чая","A morning cup of tea"));
    }
    lastPreset.current = preset;
  }, [preset, draft, project, t]);
  const composer = useRef<HTMLTextAreaElement>(null);
  const titleRef = useRef<HTMLHeadingElement>(null);
  const showPlan = !!draft;
  const previousView = useRef(showPlan);
  useEffect(() => {
    if (previousView.current !== showPlan) {
      previousView.current = showPlan;
      (showPlan ? titleRef.current : composer.current)?.focus();
    }
  }, [showPlan]);
  const chars=library.data?.documents.filter(d=>d.kind==="character")??[];
  const plans=library.data?.documents.filter(d=>d.kind==="plan")??[];
  const selected=chars.find(d=>d.id+"@"+d.version===actor);
  const chosen=plans.find(d=>d.id+"@"+d.version===project);
  function compose(){
    const lines=brief.trim().split(/\r?\n/).map(x=>x.trim()).filter(Boolean);
    const title=lines[0];
    if(!title||lines.length>4||lines.some(x=>x.length>100)){
      setError(t("Введите тему и до трёх действий, по 100 знаков на строку.","Enter a topic and up to three actions, 100 characters per line."));return;
    }
    const cues=[t("Общий план","Wide shot"),t("Деталь","Detail"),t("Результат","Result")];
    const shots=cues.map((cue,i)=>shot(cue,lines[i+1]??(cue+" — "+title).slice(0,100)));
    id.current=crypto.randomUUID();
    setDraft({name:title,goal:title,character:{id:"",version:1},second_character:null,workflow:null,ratio:"9:16",
      resolution:"720p",language:lang,profile:"structured_previs",music:"unspecified",captions:"unspecified",shots});
    setError("");
  }
  async function save(){
    if(!draft||!selected||lock.current)return;
    setError(""); setBusy(true);lock.current=true;
    try{
      const data={...draft,character:{id:selected.id,version:selected.version}};
      const row=await api<Saved>(libraryPath(slug)+"/plans/"+id.current+"?expected=0","PUT",data);
      setSaved(row);void cache.invalidateQueries({queryKey:["workspace",slug,"library"]});
    }catch{
      setError(t("Версия не подтверждена. Проверьте проект и права на персонажа. Черновик остался открыт.","Revision unconfirmed. Check Projects and character permissions. Your draft is still open."));
    }finally{lock.current=false;setBusy(false);}
  }
  async function attach(f:File){
    if(f.size>4096||!f.name.toLowerCase().endsWith(".txt")){
      setError(t("Выберите TXT до 4 КБ.","Choose a TXT file up to 4 KB."));return;
    }
    setBusy(true);
    try{
      const content=await f.text();
      if(content.length>406||content.includes("\0"))throw Error();
      setBrief(content.trim());setError("");
    }catch{setError(t("Нужен короткий текст из четырёх строк или меньше.","Use a short brief of up to four lines."));}
    finally{setBusy(false);}
  }
  const suggestions=[
    [/наре[зж]|фрагмент|shorts from|cut clips/i,"overview",t("Нарезка из исходника","Cut clips from a source")],
    [/субтитр|caption|титр|subtitle/i,"review",t("Правка субтитров","Edit captions")],
    [/аватар|avatar/i,"avatar",t("Говорящий персонаж","Talking avatar")],
    [/расписани|публикац|schedule|publish/i,"social",t("План публикаций","Publication plan")],
  ] as const;
  const suggestion=suggestions.find(([pattern])=>pattern.test(brief));
  const route=source==="clips"?t("Готовые MP4 и WAV → FFmpeg","Existing MP4 and WAV → FFmpeg"):
    t("Wan · ComfyUI → Piper → FFmpeg. Проверьте модели отдельно.","Wan · ComfyUI → Piper → FFmpeg. Check the models separately.");
  return <div className="desk-agent">
    {!draft&&<div className="agent-heading"><Sparkles aria-hidden/><h2>{t("Какой ролик соберём?","What shall we make?")}</h2>
      <p>{t("Локальный планировщик по шаблону. Перед выходом из студии или сменой аккаунта сохраните проект.","Local template planner. Save your project before leaving the workspace or switching accounts.")}</p></div>}
    {!draft?<form className="agent-input" onSubmit={e=>{e.preventDefault();compose();}}>
      <label>{t("Задача для Factory Agent","Task for Factory Agent")}
        <textarea ref={composer} disabled={busy||!!chosen} rows={4} maxLength={406} value={brief} onChange={e=>setBrief(e.target.value)}
          placeholder={t("Опишите тему. На следующих строках можно задать действия для трёх сцен.","Enter a topic. Add up to three more lines for the scene actions.")}/></label>
      <div className="agent-bar">
        <input hidden ref={file} type="file" accept=".txt" onChange={e=>{const f=e.target.files?.[0];e.target.value="";if(f)void attach(f);}}/>
        <button type="button" className="btn" disabled={busy||!!chosen||!!brief} title={t("Для импорта очистите поле. TXT до 4 КБ.","Clear the brief to import a TXT file up to 4 KB.")} onClick={()=>file.current?.click()}><Paperclip aria-hidden/> TXT</button>
        <select className="input" aria-label={t("Проект","Project")} value={project} onChange={e=>setProject(e.target.value)}>
          <option value="">{t("Новый проект","New project")}</option>
          {plans.map(p=><option key={p.id} value={p.id+"@"+p.version}>{p.name} · v{p.version}</option>)}
        </select>
        <select className="input" disabled={!!chosen} value={source} onChange={e=>setSource(e.target.value)} aria-label={t("Способ сборки","Production route")}>
          <option value="clips">{t("Свои файлы","My files")}</option><option value="local">{t("Локальная GPU","Local GPU")}</option>
          <option disabled>{t("Внешний API · недоступен","External API · unavailable")}</option>
        </select>
        {!chosen&&<button type="submit" className="btn btn--primary" disabled={busy||!brief.trim()}>{t("Составить план","Plan video")}<ArrowRight aria-hidden/></button>}
      </div>
    </form>:<div className="agent-request">{brief}</div>}
    {!draft&&!chosen&&suggestion&&<p>{t("Для этой задачи есть отдельный инструмент.","There is a dedicated tool for this task.")} <Link to={accountPath(slug,suggestion[1])}>{suggestion[2]} <ArrowRight aria-hidden/></Link></p>}
    {library.isError && <ErrorState error={library.error} onRetry={()=>void library.refetch()}/>}
    {chosen&&!draft?<Assignment slug={slug} project={chosen} key={chosen.id+":"+chosen.version}/>:!draft?
      <div className="agent-examples">{examples.map(x=><button type="button" className="btn" key={x} onClick={()=>setBrief(x)}>{x}</button>)}</div>:
      <section className="agent-plan">
        <h2 tabIndex={-1} ref={titleRef}><Clapperboard aria-hidden/> {draft.name}</h2>
        <p>{route} · 9:16 · 15 {t("сек","s")}</p>
        {source==="local" && <div>
          <p>{t("Это рекомендуемый маршрут. Выбор исполнителя и запуск остаются в Daily.","Suggested route only. Choose the runner and start generation in Daily.")}</p>
          <Link to="?tab=models">{t("Проверить модели","Check models")} <ArrowRight aria-hidden/></Link>
        </div>}
        <p>{t("Лимит расходов API — 0. Генерация и права проверяются отдельно в Daily.","API spending cap is zero. Generation and rights are checked separately in Daily.")}</p>
        {saved?<><p role="status">{t("Проект сохранён","Project saved")} · v{saved.version}</p>
          <Assignment slug={slug} project={saved}/>
          <Link to={accountPath(slug,"creative-library")+"?plan="+saved.id+"&version="+saved.version}>{t("Редактировать версию","Edit revision")}</Link></>:
        <fieldset disabled={busy}>
          <legend>{t("Проверьте сцены до сохранения","Check the shots before saving")}</legend>
          {draft.shots.map((s,i)=><div className="agent-shot" key={s.scene_id}>
            <strong>{i*5}–{i*5+5} {t("с","s")}</strong>
            <label>{t("Действие","Action")} {i+1}<input className="input" maxLength={100} value={s.action} onChange={e=>setDraft({...draft,shots:draft.shots.map((v,j)=>i===j?{...v,action:e.target.value}:v)})}/></label>
            <label>{t("Реплика","Line")} {i+1}<input className="input" maxLength={200} value={s.dialogue} onChange={e=>setDraft({...draft,shots:draft.shots.map((v,j)=>i===j?{...v,dialogue:e.target.value}:v)})}/></label>
          </div>)}
          <label>{t("Версия персонажа","Character revision")}
            <select className="input" value={actor} onChange={e=>setActor(e.target.value)}>
              <option value="">{t("Выберите персонажа","Select a character")}</option>
              {chars.map(c=><option value={c.id+"@"+c.version} key={c.id}>{c.name} · v{c.version}</option>)}
            </select></label>
          <Link target="_blank" rel="noopener" to={accountPath(slug,"creative-library")+"?tab=character"}>{t("Создать персонажа в новой вкладке","Create character in new tab")} ↗</Link>
          <div className="agent-bar"><button type="button" className="btn" onClick={()=>void library.refetch()}>{t("Обновить список","Refresh list")}</button>
            <button type="button" className="btn btn--primary" onClick={()=>void save()} disabled={!selected||draft.shots.some(s=>!s.action.trim())}>{t("Подтвердить и сохранить проект","Confirm and save project")}</button></div>
        </fieldset>}
        <button disabled={busy} className="btn" onClick={()=>{setDraft(null);setSaved(null);setError("");}}>{t("Вернуться к запросу","Back to brief")}</button>
      </section>}
    {error && <p role="alert">{error}</p>}
    {!draft&&<p>{t("План без оплаты API. Текст обрабатывается на компьютере.","No API charge for planning. Text stays on this computer.")} <Link to="?tab=models">{t("Проверить модели","Check models")}</Link></p>}
  </div>;
}
