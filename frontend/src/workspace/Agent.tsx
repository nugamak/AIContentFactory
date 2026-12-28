import { useEffect, useRef, useState } from "react";
import { ArrowRight, Clapperboard, Paperclip } from "lucide-react";
import { Link } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { shot, type Compiled, type Plan, type Revision } from "../creative/types";
import { accountPath } from "../layout/AccountContext";
import { useLocalCopy } from "../pages/socialTools";
import { ErrorState } from "../components/states";
import { useI18n } from "../i18n";
import { useLibrary } from "./library";
import { ThinkingSphere } from "./ThinkingSphere";
import { QwenProposal } from "../creative/QwenProposal";
import { Assignment } from "../pages/DailyAssignment";

type Saved = Revision<Compiled>;
const libraryPath=(slug:string)=>"/api/accounts/"+encodeURIComponent(slug)+"/creative-library";

export function Agent({slug,preset}:{slug:string;preset:string|null}) {
  const {lang}=useI18n(), t=useLocalCopy(), library=useLibrary(slug), cache=useQueryClient();
  const examples=[
    t("Утренняя чашка чая","A morning cup of tea"),
    t("Распаковка камеры","Unboxing a camera"),
    t("Лёгкий завтрак","A quick breakfast"),
  ];
  const [brief,setBrief]=useState(preset==="short"?examples[0]!:"");
  const [fromModel,setFromModel]=useState(false);
  const [project,setProject]=useState(""),[actor,setActor]=useState("");
  const [draft,setDraft]=useState<Plan|null>(null),[saved,setSaved]=useState<Saved|null>(null);
  const [source,setSource]=useState("clips"),[error,setError]=useState("");
  const [pending,setPending]=useState<"reading"|"saving"|null>(null);
  const busy=pending!==null;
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
    setFromModel(false);
    id.current=crypto.randomUUID();
    setDraft({name:title,goal:title,character:{id:"",version:1},second_character:null,workflow:null,ratio:"9:16",
      resolution:"720p",language:lang,profile:"structured_previs",music:"unspecified",captions:"unspecified",shots});
    setError("");
  }
  async function save(){
    if(!draft||!selected||lock.current)return;
    if(fromModel&&(selected.id!==draft.character.id||selected.version!==draft.character.version))return;
    setError(""); setPending("saving");lock.current=true;
    try{
      const data={...draft,character:{id:selected.id,version:selected.version}};
      const row=await api<Saved>(libraryPath(slug)+"/plans/"+id.current+"?expected=0","PUT",data);
      setSaved(row);void cache.invalidateQueries({queryKey:["workspace",slug,"library"]});
    }catch{
      setError(t("Версия не подтверждена. Проверьте проект и права на персонажа. Черновик остался открыт.","Revision unconfirmed. Check Projects and character permissions. Your draft is still open."));
    }finally{lock.current=false;setPending(null);}
  }
  async function attach(f:File){
    if(f.size>4096||!f.name.toLowerCase().endsWith(".txt")){
      setError(t("Выберите TXT до 4 КБ.","Choose a TXT file up to 4 KB."));return;
    }
    setPending("reading");
    try{
      const content=await f.text();
      if(content.length>406||content.includes("\0"))throw Error();
      setBrief(content.trim());setError("");
    }catch{setError(t("Нужен короткий текст из четырёх строк или меньше.","Use a short brief of up to four lines."));}
    finally{setPending(null);}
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
  // An acknowledged save stays visible across the library refresh it triggers.
  const state=pending ?? (saved ? "saved" : error ? "error" : library.isFetching ? "library"
    : library.isError ? "library-error" : draft ? "draft" : "idle");
  const labels={
    idle:"Copilot",
    reading:t("Чтение TXT…","Reading TXT…"),
    library:t("Загрузка библиотеки…","Loading library…"),
    "library-error":t("Ошибка загрузки библиотеки","Library unavailable"),
    draft:t("Черновик проекта","Project draft"),
    saving:t("Сохранение проекта…","Saving project…"),
    saved:t("Проект сохранён","Project saved")+" · v"+saved?.version,
    error:draft ? t("Сохранение не подтверждено","Save unconfirmed") : t("Проверьте запрос","Check the brief"),
  };
  const activity=<ThinkingSphere state={state} label={labels[state]}/>;
  return <div className="desk-agent">
    {!draft&&<div className="agent-heading">{activity}<h2>{t("Какой ролик соберём?","What shall we make?")}</h2>
      <p>{t("Опишите идею. Qwen предложит три сцены по пять секунд. Без модели можно начать с резервного шаблона.","Describe your idea. Qwen can draft three five-second shots. A fallback template works without a model.")}</p></div>}
    {!draft?<div className="agent-input">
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
      </div>
      {!chosen&&<>
        <div className="agent-bar">
          <label>{t("Герой для Qwen","Character for Qwen")}
            <select className="input" disabled={busy} value={actor} onChange={e=>setActor(e.target.value)}>
              <option value="">{t("Выберите вымышленного героя","Choose a fictional character")}</option>
              {chars.map(c=><option value={c.id+"@"+c.version} key={c.id}>{c.name} · v{c.version}</option>)}
            </select>
          </label>
          <Link target="_blank" rel="noopener" to={accountPath(slug,"creative-library")+"?tab=character"}>{t("Новый персонаж","New character")} ↗</Link>
          <button type="button" className="btn" onClick={()=>void library.refetch()}>{t("Обновить героев","Refresh characters")}</button>
        </div>
        <QwenProposal slug={slug} brief={brief} source={selected&&!busy?{mode:"initial",character_id:selected.id,character_version:selected.version}:null}
          apply={(lines,request)=>{
            if (!selected || request.source.mode!=="initial") return;
            const name=request.instruction.split(/\r?\n/)[0]!.slice(0,100);
            setBrief(request.instruction);setFromModel(true);setError("");id.current=crypto.randomUUID();
            setDraft({name,goal:name,character:{id:selected.id,version:selected.version},second_character:null,workflow:null,ratio:"9:16",
              resolution:"720p",language:"ru",profile:"structured_previs",music:"unspecified",captions:"unspecified",
              shots:lines.map(row=>({...shot(),...row}))});
          }}/>
        <button type="button" className="btn" disabled={busy||!brief.trim()} onClick={compose}>
          {t("Составить план по шаблону · без ИИ","Plan video from template · no AI")}<ArrowRight aria-hidden/>
        </button>
      </>}
    </div>:<div className="agent-request">{brief}</div>}
    {!draft&&!chosen&&suggestion&&<p>{t("Для этой задачи есть отдельный инструмент.","There is a dedicated tool for this task.")} <Link to={accountPath(slug,suggestion[1])}>{suggestion[2]} <ArrowRight aria-hidden/></Link></p>}
    {library.isError && <ErrorState error={library.error} onRetry={()=>void library.refetch()}/>}
    {chosen&&!draft?<Assignment slug={slug} project={chosen} key={chosen.id+":"+chosen.version}/>:!draft?
      <div className="agent-examples">{examples.map(x=><button type="button" className="btn" key={x} onClick={()=>setBrief(x)}>{x}</button>)}</div>:
      <section className="agent-plan">
        <h2 tabIndex={-1} ref={titleRef}><Clapperboard aria-hidden/> {draft.name}</h2>
        <strong>{fromModel?t("Основа — ответ локального Qwen","Based on local Qwen output"):t("Резервный шаблон · без ИИ","Fallback template · no AI")}</strong>
        <p>{route} · 9:16 · 15 {t("сек","s")}</p>
        {source==="local" && <div>
          <p>{t("Это рекомендуемый маршрут. Выбор исполнителя и запуск остаются в Daily.","Suggested route only. Choose the runner and start generation in Daily.")}</p>
          <Link to="?tab=models">{t("Проверить модели","Check models")} <ArrowRight aria-hidden/></Link>
        </div>}
        <p>{t("Лимит расходов API — 0. Генерация и права проверяются отдельно в Daily.","API spending cap is zero. Generation and rights are checked separately in Daily.")}</p>
        {!saved&&<fieldset disabled={busy}>
          <legend>{t("Проверьте сцены до сохранения","Check the shots before saving")}</legend>
          {draft.shots.map((s,i)=><div className={fromModel?"agent-shot agent-shot--qwen":"agent-shot"} key={s.scene_id}>
            <strong>{i*5}–{i*5+5} {t("с","s")}</strong>
            {fromModel&&<label>{t("Место","Location")} {i+1}<input className="input" maxLength={100} value={s.scene}
              onChange={e=>setDraft({...draft,shots:draft.shots.map((v,j)=>i===j?{...v,scene:e.target.value}:v)})}/></label>}
            <label>{t("Действие","Action")} {i+1}<input className="input" maxLength={100} value={s.action} onChange={e=>setDraft({...draft,shots:draft.shots.map((v,j)=>i===j?{...v,action:e.target.value}:v)})}/></label>
            <label>{t("Реплика","Line")} {i+1}<input className="input" maxLength={200} value={s.dialogue} onChange={e=>setDraft({...draft,shots:draft.shots.map((v,j)=>i===j?{...v,dialogue:e.target.value}:v)})}/></label>
          </div>)}
          <label>{t("Версия персонажа","Character revision")}
            <select className="input" disabled={fromModel} value={actor} onChange={e=>setActor(e.target.value)}>
              <option value="">{t("Выберите персонажа","Select a character")}</option>
              {chars.map(c=><option value={c.id+"@"+c.version} key={c.id}>{c.name} · v{c.version}</option>)}
            </select></label>
          <Link target="_blank" rel="noopener" to={accountPath(slug,"creative-library")+"?tab=character"}>{t("Создать персонажа в новой вкладке","Create character in new tab")} ↗</Link>
          <div className="agent-bar"><button type="button" className="btn" onClick={()=>void library.refetch()}>{t("Обновить список","Refresh list")}</button>
            <button type="button" className="btn btn--primary" onClick={()=>void save()} disabled={!selected||draft.shots.some(s=>!s.scene.trim()||!s.action.trim())}>{t("Подтвердить и сохранить проект","Confirm and save project")}</button></div>
        </fieldset>}
        {activity}
        {saved&&<>
          <Assignment slug={slug} project={{...saved,digest:saved.payload.sha256}}/>
          <Link to={accountPath(slug,"creative-library")+"?plan="+saved.id+"&version="+saved.version}>{t("Редактировать версию","Edit revision")}</Link></>}
        <button disabled={busy} className="btn" onClick={()=>{setDraft(null);setSaved(null);setError("");}}>{t("Вернуться к запросу","Back to brief")}</button>
      </section>}
    {error && <p role="alert">{error}</p>}
    {!draft&&<p>{t("План без оплаты API. Текст обрабатывается на компьютере.","No API charge for planning. Text stays on this computer.")} <Link to="?tab=models">{t("Проверить модели","Check models")}</Link></p>}
  </div>;
}
