import { lazy, Suspense } from "react";
import { useQueryClient } from "@tanstack/react-query";
const FormatBrowser = lazy(() => import("./FormatBrowser").then(m => ({ default: m.FormatBrowser })));
import { DiscardChanges } from "./DiscardChanges";
import { ProjectMaterials } from "./ProjectMaterials";
import { sourceCard } from "./recipes";
import { CardDetails, OriginalBrief, originalBriefs, RecipeNotes, type LoadedReference } from "./OriginalBrief";
import { Fragment, useEffect, useLayoutEffect, useMemo, useRef, useState, useTransition } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { api, ApiError } from "../api/client";
import { useI18n } from "../i18n";
import { useCurrentAccount, accountPath } from "../layout/AccountContext";
import { CreativeCatalog } from "./CreativeCatalog";
import { People, type NewCharacter } from "./People";
import { referenceKey } from "./referenceBindings";
import { DirectorControls, directorWarnings } from "./DirectorControls";
import { StageEditor } from "./StageEditor";
import cameraDurations from "./camera-durations.json";
import { Assignment } from "../pages/DailyAssignment";
import { QwenProposal } from "./QwenProposal";
import { LocalScript } from "./LocalScript";
import { ShotRevisionPreview } from "./ShotRevisionPreview";
import { exportFile, identifiedPlan, shot } from "./types";
import { comfyShotRequest, supportsComfyShot } from "./comfyShot";
import type { Card, Compiled, Kind, Library, Message, Person, Plan, Pointer, Revision, Shot, Summary } from "./types";
import "./creative.css";

const sections = {character:["Персонажи","Characters"],camera:["Камера","Camera"],style:["Стили","Styles"],light:["Свет","Lighting"],
  recipe:["Рецепты","Prompt recipes"],reference:["Референсы","References"],board:["Раскадровка","Storyboard"],workflow:["Процессы","Workflow presets"]} as const;
type Section=keyof typeof sections;
const shotFields: Record<string, [string,string]> = {
  scene:["Место","Location"],action:["Главное действие","Main action"],start_pose:["Начальная поза","Start pose"],end_state:["Конечное состояние","End state"],
  target:["Цель камеры или правки","Camera or edit target"],spatial_position:["Расположение объектов","Spatial positions"],outfit:["Одежда","Wardrobe"],
  emotion:["Видимые признаки эмоции","Visible emotion cues"],dialogue:["Реплика и голос","Dialogue and voice"],preservation:["Что сохранить","What to preserve"],
  easing:["Ускорение и замедление","Easing"],camera_direction:["Своя инструкция камеры","Custom camera direction"],lighting_direction:["Своя схема света","Custom lighting"],
  style_direction:["Своя инструкция стиля","Custom art direction"],note:["Дополнительная правка","Additional change"]};
const basicShotFields = ["scene", "action", "dialogue"];
const warnings:Record<string,[string,string]>={
  ...directorWarnings,
  EXACT_FRAME_PAIR_REQUIRED:["Для режима крайних кадров оставьте два изображения — первое и последнее","For first/last mode select exactly the two frame images"],
  IMAGE_COUNT_EXCEEDED:["Превышено число изображений","Too many reference images"],AUDIO_COUNT_EXCEEDED:["Превышено число аудиофайлов","Too many audio references"],REFERENCE_COUNT_EXCEEDED:["Слишком много референсов","Too many references in total"],
  IMAGE_REFERENCE_REQUIRED:["Добавьте референс изображения","Add an image reference"],
  TARGET_REQUIRED:["Укажите объект правки","Specify the edit target"],PRESERVATION_REQUIRED:["Опишите, что должно сохраниться","Specify what the edit should preserve"],
  END_STATE_REQUIRED:["Укажите конечное состояние","Specify the end state"],START_POSE_REQUIRED:["Укажите начальную позу","Specify the start pose"],
  SPATIAL_POSITION_REQUIRED:["Укажите позиции обоих персонажей","Specify both actors’ positions"],
  STILL_MODEL_REQUIRED:["Для изображения нужен профиль генерации изображений","A still-image model is required"],
  EDIT_AUTO_DURATION_REQUIRED:["API использует длительность исходного видео при правке","The editing API requires automatic source duration"],
  PROFILE_UNVERIFIED:["Параметры этого маршрута не проверены","Route capabilities are unverified"],RESOLUTION_UNSUPPORTED:["Разрешение недоступно для этой модели","Resolution unsupported on this model"],
  DURATION_UNSUPPORTED:["Длительность кадра за пределами профиля","Shot duration outside the model range"],ADAPTIVE_RATIO_REQUIRED:["Для этого режима нужно adaptive","This mode requires adaptive ratio"],
  PORTRAIT_PROVIDER_AUTHORIZATION_REQUIRED:["Для реального лица нужна отдельная авторизация провайдера","Real faces require separate provider authorization"],MODE_UNVERIFIED:["Поддержка операции не подтверждена","Operation support unverified"],
  TEXT_LIMIT_UNVERIFIED:["Лимит текста не подтверждён","Text limit unverified"],LONG_DRAFT_REVIEW:["Длинный текст требует проверки","Review this long draft"],
  VIDEO_COUNT_EXCEEDED:["Слишком много видеореференсов","Too many video references"],REFERENCE_DURATION_UNKNOWN:["Неизвестна длительность референса","Reference duration unknown"],
  REFERENCE_DURATION_EXCEEDED:["Превышена суммарная длительность референсов","Total reference duration exceeded"],SECOND_CHARACTER_REQUIRED:["Выберите второго персонажа","Select a second character"],
  FRAME_BINDINGS_REQUIRED:["Нужны привязки первого и последнего кадров","Bind the first and last frames"],VIDEO_REFERENCE_REQUIRED:["Требуется видеореференс","A video reference is required"]};

function Studio({slug}:{slug:string}) {
  const {lang}=useI18n();
  const {account}=useCurrentAccount();
  const [params,setParams]=useSearchParams();
  // A slow picker read or save must never navigate back to a previous account or visit.
  const {key:visitKey,pathname,search}=useLocation();
  // The address bar can already point at a different account while React
  // is still committing the transition and cleaning up the previous visit.
  const leftVisit=(signal:AbortSignal)=>signal.aborted ||
    window.location.pathname!==pathname || window.location.search!==search;
  const visit=useRef<AbortController|null>(null);
  useLayoutEffect(()=>{
    const active=new AbortController();
    visit.current=active;
    return ()=>active.abort();
  },[visitKey]);
  const linkedPlan=params.get("plan"), linkedVersion=Number(params.get("version"));
  const entry=params.get("entry")??"", job=params.get("job")??"";
  const linked=!!linkedPlan && /^[a-f0-9-]{36}$/i.test(linkedPlan) && Number.isSafeInteger(linkedVersion) && linkedVersion>0
    && ((!entry && !job) || [entry,job].every(id=>/^[0-9A-HJKMNP-TV-Z]{26}$/.test(id)));
  const t:Message=(ru,en)=>lang==="ru"?ru:en;
  const root="/api/accounts/"+encodeURIComponent(slug)+"/creative-library";
  const cache=useQueryClient();
  const textOwner=account?.slug===slug && !["plan","version","entry","job"].some(k=>params.has(k)) ? account.id : null;
  const [lib,setLib]=useState<Library|null>(null);
  const readDraft=useRef<()=>NewCharacter|null>(null);
  const [pendingDraft,retain]=useState<{accountId:string; value:NewCharacter}|null>(null);
  // Restore once, only on the next successful read in this account. The
  // whole editor still unmounts while access is unavailable.
  useLayoutEffect(()=>{if(lib && pendingDraft) retain(null);},[lib,pendingDraft]);
  const [tab,setTab]=useState<Section>(params.get("formats")==="1" ? "workflow" : params.get("tab")==="character"?"character":"camera");
  const [working,setBusy]=useState(false);
  const [movingPin,startPinChange]=useTransition();
  const busy=working || movingPin;
  const [message,setMessage]=useState("");
  const [problem,setProblem]=useState("");
  const [position,setPosition]=useState(0);
  const [initialAngle,setInitialAngle]=useState("");
  const [starter,setStarter]=useState("");
  const titleRef=useRef<HTMLInputElement>(null);
  const shotSelects=useRef<Partial<Record<Kind,HTMLSelectElement|null>>>({});
  const appliedKind=useRef<Kind|null>(null);
  useEffect(()=>{
    const kind=appliedKind.current;
    if(tab!=="board" || !kind) return;
    appliedKind.current=null;
    (kind==="workflow"?titleRef.current:shotSelects.current[kind])?.focus();
  },[tab]);
  const [compiled,setCompiled]=useState<Compiled|null>(null);
  const [planId,setPlanId]=useState(()=>crypto.randomUUID() as string);
  const [version,setVersion]=useState(0);
  const [saved,setSaved]=useState<{compiled:Compiled;plan:Plan}|null>(null);
  const initial=():Plan=>({name:"",goal:"",character:{id:"",version:1},second_character:null,workflow:null,ratio:"9:16",resolution:"720p",language:lang,
    profile:"structured_previs",music:"unspecified",captions:"unspecified",shots:[shot()]});
  const [plan,setPlan]=useState<Plan>(initial);
  const blankPlan=useRef(plan);
  const firstRead=useRef(true);
  // Only free text on a new, unbound board survives route changes in this tab.
  // Always start from the current blank plan to generate fresh local identities.
  useLayoutEffect(()=>{
    if(!lib || !textOwner)return;
    const queryKey=["creative-new-board",textOwner,slug];
    if(firstRead.current){
      firstRead.current=false;
      const input=cache.getQueryData<Pick<Plan,"name"|"goal"|"profile"|"language">>(queryKey);
      if(input && !version && plan===blankPlan.current && lib.profiles[plan.profile] &&
          input.profile===plan.profile && input.language===plan.language){
        setPlan({...plan,name:input.name,goal:input.goal});
        setMessage(t("Восстановлены только название и цель новой раскадровки. Проверьте остальные поля.",
          "Only the new storyboard’s title and goal were restored. Check the remaining fields."));
        return;
      }
    }
    if(!version && !plan.character.id && !plan.second_character && !plan.workflow && (plan.name || plan.goal))
      cache.setQueryData(queryKey,{name:plan.name,goal:plan.goal,profile:plan.profile,language:plan.language});
    else cache.removeQueries({queryKey,exact:true});
  },[cache,textOwner,slug,lib,plan,version]);
  const pendingPicker=useRef<HTMLSelectElement|HTMLButtonElement|null>(null);
  useLayoutEffect(()=>{
    if(busy)return;
    const picker=pendingPicker.current;
    pendingPicker.current=null;
    if(picker?.isConnected && document.activeElement===document.body)picker.focus({preventScroll:true});
  },[busy]);
  function rememberBoard(row?:Revision<Compiled>){
    // Drop the originating Daily job when switching the saved document or starting over.
    const next=new URLSearchParams(params);
    for(const field of ["plan","version","entry","job"])next.delete(field);
    if(row){next.set("plan",row.id);next.set("version",String(row.version))}
    // BrowserRouter replaces the URL before committing the new visit. Keep
    // the picker busy until that visit owns its own abort signal.
    startPinChange(()=>setParams(next,{replace:true,preventScrollReset:true}));
  }
  useEffect(()=>{
    // Follow incoming URLs only. A successful picker read or save has already loaded this pin.
    if(!linked || (linkedPlan===planId && linkedVersion===version))return;
    const ctl=new AbortController();
    setBusy(true);setTab("board");
    api<Revision<Compiled>>(root+"/documents/plan/"+linkedPlan+"?version="+linkedVersion,"GET",undefined,{signal:ctl.signal})
      .then(row=>{
        if(ctl.signal.aborted)return;
        const loaded = identifiedPlan(row.payload.document.plan,row.id,row.version);
        setPlan(loaded);setPlanId(row.id);setVersion(row.version);setCompiled(row.payload);setPosition(0);
        setSaved({compiled:row.payload,plan:loaded});
      }).catch(e=>{if(!ctl.signal.aborted)setProblem(String(e));})
      .finally(()=>{if(!ctl.signal.aborted)setBusy(false);});
    return ()=>ctl.abort();
  },[root,linked,linkedPlan,linkedVersion]);
  const [cast,setCast]=useState<Revision<Person>[]>([]);
  const first=plan.character, second=plan.second_character;
  const pointers=useMemo(()=>[first,second].filter((p):p is Pointer=>!!p?.id),[first,second]);
  // Keep the editor and materials summary on the same account-local versions during a switch.
  const references=useMemo<LoadedReference[]>(()=>cast
    .filter(row=>pointers.some(p=>p.id===row.id && p.version===row.version))
    .flatMap(row=>row.payload.references.map(r=>({
      version:row.version, fictional:row.payload.person==="fictional", ref:r,
      key:referenceKey(row.id,r),label:row.payload.name+" · "+r.role+" · "+r.digest.slice(0,8),
    }))),[cast,pointers]);
  const libraryAvailable=lib!==null;
  useEffect(()=>{
    setCast([]);
    if(!libraryAvailable)return;
    const cancel=new AbortController();
    Promise.all(pointers.map(p=>api<Revision<Person>>(root+"/documents/character/"+p.id+"?version="+p.version,"GET",undefined,{signal:cancel.signal})))
      .then(rows=>{if(!cancel.signal.aborted)setCast(rows)})
      .catch(error=>{
        if(cancel.signal.aborted)return;
        const hint=error instanceof ApiError && [401,403].includes(error.status)
          ? t("Версия персонажа недоступна. Проверьте доступ к аккаунту.","Character version unavailable. Check your account access.")
          : t("Не удалось загрузить выбранную версию персонажа.","Could not load the selected character version.");
        // A parallel list read may already have reported a confirmed save.
        setProblem(current=>current || hint);
      });
    return ()=>cancel.abort();
  },[root,pointers,libraryAvailable]);
  useEffect(()=>{const cancel=new AbortController();
    api<Library>(root,"GET",undefined,{signal:cancel.signal}).then(setLib).catch(e=>{if(!cancel.signal.aborted)setProblem(String(e))});
    return ()=>cancel.abort();
  },[root]);
  // Character and storyboard saves can overlap. A slower, older GET must not
  // remove a confirmed revision or replace the next account's library.
  const listRead=useRef<AbortController|null>(null);
  useLayoutEffect(()=>()=>listRead.current?.abort(),[root]);
  function remember(summary:Summary) {
    setLib(prev=>prev && {...prev,documents:[summary,...prev.documents.filter(d=>
      d.kind!==summary.kind || d.id!==summary.id)]});
  }
  async function refresh(character?:Summary){
    if(!visit.current || visit.current.signal.aborted)return;
    listRead.current?.abort();
    const read=new AbortController();
    listRead.current=read;
    try {
      const next=await api<Library>(root,"GET",undefined,{signal:read.signal});
      if(read.signal.aborted)return;
      if(character && !next.documents.some(d=>d.kind==="character" && d.id===character.id && d.version>=character.version))
        throw Error("Incomplete character list");
      setLib(next);
    } catch(error) {
      if(read.signal.aborted)return;
      if(error instanceof ApiError && [401,403,404].includes(error.status)){
        if(readDraft.current) {
          const value=character ? null : readDraft.current();
          retain(account?.id && value ? {accountId:account.id,value} : null);
        }
        setLib(null);
        const saved=character?t(`Персонаж v${character.version} сохранён. `,`Character v${character.version} saved. `):"";
        setProblem(saved+t("Библиотека недоступна. Проверьте доступ к аккаунту.","Library unavailable. Check your account access."));
        return;
      }
      throw error;
    }
  }
  async function act(fn:()=>Promise<void>){if(busy)return;setBusy(true);setProblem("");setMessage("");try{await fn()}catch(e){
    setProblem(e instanceof ApiError&&e.code==="STALE_VERSION"?t("Сохранена другая версия. Ваш черновик остаётся открыт.","Another version was saved. Your draft is still open."):String(e));
  }finally{setBusy(false)}}
  function change(p:Plan){setPlan(p);setCompiled(null);setMessage("");setProblem("")}
  function selectActor(key: "character" | "second_character", next: Pointer | null) {
    void act(async () => {
      const previous = plan[key];
      let shots = plan.shots;
      let removed = false;
      if (previous?.id) {
        const prefix = previous.id + ":";
        if (shots.some(s => s.bindings?.some(binding => binding.startsWith(prefix)))) {
          const keep = new Set<string>();
          if (next?.id === previous.id) {
            const row = await api<Revision<Person>>(root + "/documents/character/" + next.id + "?version=" + next.version);
            for (const ref of row.payload.references) keep.add(referenceKey(row.id,ref));
          }
          shots = shots.map(s => {
            if (!s.bindings) return s;
            const bindings = s.bindings.filter(binding => !binding.startsWith(prefix) || keep.has(binding));
            if (bindings.length === s.bindings.length) return s;
            removed = true;
            return {...s, bindings};
          });
        }
      }
      if(key==="second_character" && !next)shots=shots.map(s=>s.stage?{...s,stage:{...s.stage,secondary:null,
        focus:s.stage.focus==="secondary"?"primary":s.stage.focus}}:s);
      change({...plan, shots, [key]: next ?? (key === "character" ? {id:"", version:1} : null)});
      if (removed) setMessage(t("Недоступные референсы персонажа сняты с кадров. Проверьте выбор.", "Unavailable character references were removed from the shots. Review the selection."));
    });
  }
  function editShot(values:Partial<Shot>){change({...plan,shots:plan.shots.map((s,i)=>i===position?{...s,...values}:s)})}
  function moveShot(offset:number) {
    const shots=[...plan.shots];
    const destination=position+offset;
    shots.splice(destination,0,shots.splice(position,1)[0]!);
    setPosition(destination);change({...plan,shots});
  }
  function navigate(section:Section){setTab(section);}
  function apply(card:Card){
    if(card.kind==="workflow"){
      const cams=card.details.cameras as string[];
      const moments=[t("Завязка","Opening"),t("Демонстрация","Demonstration"),t("Результат","Outcome")];
      const actions=[t("Герой замечает предмет","The character notices the object"),t("Герой показывает его в действии","The character demonstrates it"),t("Герой оценивает результат","The character examines the result")];
      change({...plan,name:plan.name||card.name[lang],goal:plan.goal||card.text[lang],workflow:card.id,shots:moments.map((name,i)=>({...shot(name,actions[i]!),camera:cams[i%cams.length]!,style:String(card.details.style),recipe:String(card.details.recipe)}))});
      setPosition(0)
    }else {editShot({[card.kind==="light"?"light":card.kind]:card.id})}
    appliedKind.current=card.kind;
    navigate("board");setMessage(t("Карточка применена к раскадровке","Card applied to storyboard"));
  }
  async function compile(save:boolean){
    if(save){
      const {signal}=visit.current!;
      // The write may already have committed. Discard its navigation on exit, never repeat it.
      const row=await api<Revision<Compiled>>(root+"/plans/"+planId+"?expected="+version,"PUT",plan);
      if(leftVisit(signal))return;
      if(row.id!==planId)throw new Error(t("Не удалось подтвердить раскадровку.","Could not verify the storyboard."));
      setVersion(row.version);setCompiled(row.payload);setSaved({compiled:row.payload,plan});
      remember({id:row.id,version:row.version,name:plan.name,kind:"plan"});
      rememberBoard(row);
      setMessage(t("Версия раскадровки сохранена","Storyboard version saved"));
      try{await refresh()}catch{
        setProblem(t(`Раскадровка v${row.version} сохранена. Список не обновился. Для обновления перезагрузите страницу.`,
          `Storyboard v${row.version} saved. The list did not update. Reload the page to refresh it.`));
      }
    }
    else {setCompiled(await api<Compiled>(root+"/preview","POST",plan));setMessage(t("Локальный текст подготовлен","Local prompt ready"))}
  }
  function loadPlan(picker:HTMLSelectElement,key:string,ver?:number){void act(async()=>{
    pendingPicker.current=document.activeElement===picker ? picker : null;
    const {signal}=visit.current!;
    const row=await api<Revision<Compiled>>(root+"/documents/plan/"+key+(ver?"?version="+ver:""),"GET",undefined,{signal});
    if(leftVisit(signal))return;
    if(row.id!==key || (ver!==undefined && row.version!==ver))
      throw new Error(t("Не удалось подтвердить версию раскадровки.","Could not verify the storyboard version."));
    const loaded = identifiedPlan(row.payload.document.plan,row.id,row.version);
    if(textOwner && !version)cache.removeQueries({queryKey:["creative-new-board",textOwner,slug],exact:true});
    setPlan(loaded);setPlanId(key);setVersion(row.version);setCompiled(row.payload);setPosition(0);
    setSaved({compiled:row.payload,plan:loaded});
    rememberBoard(row);
  })}
  type Switch = {picker:HTMLSelectElement; id:string; version?:number} | {picker:HTMLButtonElement};
  const [leaving,setLeaving]=useState<Switch|null>(null);
  function openBoard(target:Switch){
    if("id" in target){
      loadPlan(target.picker,target.id,target.version);
      return;
    }
    if(params.has("plan")){
      if(document.activeElement===target.picker)pendingPicker.current=target.picker;
      rememberBoard();
    }
    setSaved(null);setPlanId(crypto.randomUUID());setVersion(0);setPosition(0);
    setStarter("");blankPlan.current=initial();change(blankPlan.current);
  }
  function chooseBoard(target:Switch){
    if(busy || leaving)return;
    const base=saved?.plan ?? blankPlan.current;
    if(base===plan || JSON.stringify(base)===JSON.stringify(plan))openBoard(target);
    else setLeaving(target);
  }
  const current=plan.shots[position]!;
  const validTimes = plan.shots.every(s => Number.isInteger(s.duration) && s.duration >= 1 && s.duration <= 60);
  const start = plan.shots.slice(0,position).reduce((sum,s) => sum + s.duration, 0);
  const total = plan.shots.reduce((sum,s) => sum + s.duration, 0);
  const frozen = version > 0 && saved && plan === saved.plan;
  const dailyHint = total > 15
    ? t(`Для Daily сократите план на ${total-15} с.`, `For Daily, shorten the plan by ${total-15} s.`)
    : total < 15
      ? t(`Для Daily добавьте ${15-total} с.`, `For Daily, add ${15-total} s.`)
      : !frozen ? t("Для перехода в Daily сохраните раскадровку.", "Freeze this storyboard to open Daily.") : "";
  const durations:Record<string,{min_s:number;max_s:number}> = cameraDurations.ranges;
  const timing = durations[current.camera];
  const canCompile=Boolean(plan.name.trim()&&plan.goal.trim()&&plan.character.id&&validTimes&&plan.shots.every(s=>s.action.trim()&&s.scene.trim()));
  const workflows=lib?.cards.filter(card=>card.kind==="workflow")??[];
  const originals=originalBriefs(t);
  const excerpt=sourceCard(t);
  const original=originals.find(item=>item.id===starter);
  const starterCard=workflows.find(card=>card.id===starter);
  const showStarter=version===0 && !plan.workflow && plan.shots.length===1 && !current.scene && !current.action && workflows.length>0;
  const goalInput=<label>{t("Цель ролика","Video goal")}<input value={plan.goal} maxLength={100} onChange={e=>change({...plan,goal:e.target.value})}/></label>;
  const chosenWorkflow=workflows.find(card=>card.id===plan.workflow);
  const profile=lib?.profiles[plan.profile];
  const promptShots=compiled ? [...compiled.document.shots.filter(row=>row.number===position+1),
    ...compiled.document.shots.filter(row=>row.number!==position+1)] : [];
  const shotInput=([key,label]:[string,[string,string]])=><label key={key}>{t(...label)}<input value={String(current[key as keyof Shot])}
    maxLength={key==="scene"||key==="action"?100:1000} onChange={event=>editShot({[key]:event.target.value})}/></label>;
  return <section className="creative-studio" aria-labelledby="creative-title">
    <header><Link to={accountPath(slug,"content")}>← {t("Контент аккаунта","Account content")}</Link><h1 id="creative-title">{t("Библиотека создания видео","Creative Library")}</h1>
      <p>{slug} · {t("Локальная подготовка","Local planning")}</p></header>
    <nav aria-label={t("Разделы библиотеки","Library sections")}>{(Object.keys(sections) as Section[]).map(k=><button key={k} aria-current={tab===k?"page":undefined} disabled={busy} onClick={()=>navigate(k)}>{t(sections[k][0],sections[k][1])}</button>)}</nav>
    {problem&&<p role="alert">{problem}</p>}{!lib?<p role="status">{problem?<button onClick={()=>void act(refresh)}>{t("Повторить чтение","Reload library")}</button>:t("Загрузка локальной библиотеки…","Loading local library…")}</p>:<>
    <div hidden={tab!=="character"&&tab!=="reference"}><People root={root} lib={lib} t={t} textOwner={textOwner}
      draft={readDraft} initial={pendingDraft && pendingDraft.accountId===account?.id ? pendingDraft.value : null}
      refsOnly={tab==="reference"} refresh={refresh} onSaved={summary=>{
      remember(summary);
      const {id,version}=summary;
      setPlan(current=>current===plan && !current.character.id && current.second_character?.id!==id
        ? {...current,character:{id,version}} : current);
    }}/></div>
    {tab==="workflow" && (lib.prompt_sets || params.get("formats")==="1") && <Suspense fallback={<p role="status">…</p>}>
      <FormatBrowser key={slug} slug={slug} lang={lang} supplied={[]} initialId={params.get("set")?"set-"+params.get("set"):""}
        studio={{root:root+"/prompt-sets",plans:lib.documents.filter(d=>d.kind==="plan"),
        apply:!busy&&!linked&&showStarter&&!starter&&plan===blankPlan.current?(title,note,ratio,duration)=>{
          change({...plan,name:title.slice(0,100),ratio,shots:[{...shot(title.slice(0,100)),note,duration}]});
          navigate("board");
          setMessage(t("Заметка в черновике. Заполните цель, персонажа, сцену и действие.","Note added to the draft. Choose a goal, character, scene and action."));
        }:undefined}} onUse={!busy && showStarter && !linked ? item=>{
        setInitialAngle(item.open.section==="storyboard" ? item.open.angle : "");
        setStarter(item.open.section==="storyboard" ? item.open.template : item.id);
        navigate("board");
      } : undefined}/>
      {!showStarter && <p>{t("Сначала сохраните текущую работу и откройте новую раскадровку.", "Save current work and open a new storyboard first.")}</p>}
    </Suspense>}
    <CreativeCatalog key={account?.id} accountId={account?.id} cards={lib.cards} tab={tab}
      lang={lang} t={t} busy={busy} shotNumber={position+1} onApply={apply}/>
    {tab==="board"&&<fieldset disabled={busy} className="creative-panel"><legend>{t("Раскадровка","Storyboard")}</legend>
      <div className="creative-row"><label>{t("Сохранённые раскадровки","Saved storyboards")}<select value={version?planId:""} onChange={e=>{if(e.target.value)chooseBoard({picker:e.currentTarget,id:e.target.value})}}><option value="">—</option>
      {lib.documents.filter(d=>d.kind==="plan").map(d=><option key={d.id} value={d.id}>{d.id===planId && saved ? saved.plan.name : d.name} · v{d.id===planId && version ? version : d.version}</option>)}</select></label>
      {version>0&&<label>{t("Версия","Version")}<select value={version} onChange={e=>chooseBoard({picker:e.currentTarget,id:planId,version:Number(e.target.value)})}>{Array.from({length:lib.documents.find(d=>d.id===planId)?.version??version},(_,i)=><option key={i} value={i+1}>v{i+1}</option>)}</select></label>}
      <button onClick={e=>chooseBoard({picker:e.currentTarget})}>{t("Новая раскадровка","New storyboard")}</button></div>
      {leaving && <DiscardChanges t={t} message={t(
        "При переходе несохранённые изменения раскадровки пропадут.",
        "Switching will discard your unsaved storyboard changes.",
      )} finish={discard=>{
        setLeaving(null);
        leaving.picker.focus({preventScroll:true});
        if(discard && !busy)openBoard(leaving);
      }}/>}
      {showStarter &&
        <div className="creative-start">
          <label>{t("Шаблон по задаче", "Workflow template")}<select value={starter} onChange={event=>{setInitialAngle("");setStarter(event.target.value)}}>
            <option value="">{t("Выберите задачу", "Choose a task")}</option>
            <optgroup label={t("Оригинальный ролик", "Original video")}>
              {originals.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}
            </optgroup>
            <option value={excerpt.id}>{excerpt.name}</option>
            {workflows.map(card=><option key={card.id} value={card.id}>{card.name[lang]}</option>)}
          </select></label>
          {starter === excerpt.id ? <>
            <p>{excerpt.rights} {excerpt.placement}</p>
            <CardDetails card={excerpt} t={t}/>
            <Link to={accountPath(slug,"review")}>{t("Выбрать клип в Review", "Choose a clip in Review")}</Link>
          </> : original ? <OriginalBrief key={original.id + initialAngle} initialAngle={initialAngle} t={t} brief={original} documents={lib.documents}
            plan={plan} goalInput={goalInput} references={references} select={d=>selectActor("character",{id:d.id,version:d.version})}
            create={()=>navigate("character")} apply={next=>{
              setPosition(0); change(next); titleRef.current?.focus();
              setMessage(t("Проверьте три реплики и сохраните раскадровку для разового задания Daily.",
                "Check all three lines and save the board for a one-off Daily assignment."));
            }}/> : <>
          <p>{t("Шаблон задаёт три сцены по 5 секунд. Затем можно изменить действие, камеру, свет и стиль.",
            "A template starts with three five-second shots. You can then change the action, camera, lighting and style.")}</p>
          <button type="button" className="creative-primary" disabled={!starterCard} onClick={()=>{
            if (!starterCard) return;
            apply(starterCard);
            titleRef.current?.focus();
          }}>{t("Начать с шаблона", "Start from template")}</button></>}
        </div>}
      {version>0 && saved && plan===saved.plan && !busy && plan.language==="ru" && plan.shots.length===3 && plan.shots.every(s=>s.duration===5) &&
        <LocalScript key={planId+":"+version+":"+job} slug={slug} planId={planId} version={version} sha={saved.compiled.sha256} plan={plan} t={t}
          job={linked && entry && job && linkedPlan===planId && linkedVersion===version?{entry,id:job}:undefined}
          apply={lines=>{change({...plan,shots:plan.shots.map((s,i)=>({...s,...lines[i]}))});setPosition(0);
            setMessage(t("Сценарий в черновике. Проверьте три сцены и сохраните новую версию.","Script in draft. Review all three scenes and save a new version."));}}/>}
      {version>0 && saved && plan===saved.plan && !busy && plan.language==="ru" && !plan.second_character &&
        current.scene_id && plan.shots.length===3 && plan.shots.every(s=>s.duration===5) &&
        <details className="creative-proposal" key={slug+":"+planId+":"+version+":"+current.scene_id}>
          <summary>{t("Уточнить кадр","Refine shot")} {position+1} · Qwen</summary>
          <QwenProposal slug={slug} original={current}
            source={{mode:"scene",plan_id:planId,plan_version:version,plan_sha256:saved.compiled.sha256,scene_id:current.scene_id}}
            apply={([next],request)=>{
              const pin=request.source;
              if(!next||pin.mode!=="scene"||pin.scene_id!==current.scene_id)return;
              change({...plan,shots:plan.shots.map(s=>s.scene_id===pin.scene_id?
                {...s,action:next.action,scene:next.scene,dialogue:next.dialogue}:s)});
              setMessage(t("Изменён один кадр черновика. Проверьте и сохраните новую версию.",
                "One shot changed in the draft. Check it and save a new revision."));
            }}/>
        </details>}
      <div className="creative-grid"><label>{t("Название ролика","Video title")}<input ref={titleRef} value={plan.name} maxLength={100} onChange={e=>change({...plan,name:e.target.value})}/></label>
      {!(showStarter && original) && goalInput}
      {(["character","second_character"] as const).map(key => {
        const pointer = plan[key];
        const characters = lib.documents.filter(d => d.kind === "character");
        const selectedActor = characters.find(d => d.id === pointer?.id);
        const pinnedName = pointer && selectedActor && selectedActor.version !== pointer.version
          ? cast.find(r=>r.id===pointer.id && r.version===pointer.version)?.payload.name ?? t("Выбранная версия","Selected revision")
          : selectedActor?.name;
        const otherRole = key === "character" ? plan.second_character : plan.character;
        return <Fragment key={key}>
          <label>{key === "character" ? t("Персонаж и версия","Character and version") : t("Второй персонаж","Second character")}
            <select value={pointer?.id ?? ""} onChange={e => {
              const actor = characters.find(d => d.id === e.target.value);
              selectActor(key, actor ? {id:actor.id, version:actor.version} : null);
            }}>
              <option value="">{t("Не выбран","None selected")}</option>
              {characters.map(d => <option value={d.id} key={d.id} disabled={d.id === otherRole?.id}>{d===selectedActor ? pinnedName : d.name}</option>)}
            </select>
          </label>
          {selectedActor && pointer && <label>
            {key === "character" ? t("Версия основного персонажа","Primary character version") : t("Версия второго персонажа","Second character version")}
            <select value={pointer.version} onChange={e => selectActor(key, {id:pointer.id, version:Number(e.target.value)})}>
              {Array.from({length:Math.max(selectedActor.version, pointer.version)}, (_, i) => <option value={i+1} key={i+1}>v{i+1}</option>)}
            </select>
          </label>}
        </Fragment>;
      })}
      <label>{t("Профиль вывода","Output profile")}<select value={plan.profile} onChange={e=>change({...plan,profile:e.target.value})}>{Object.entries(lib.profiles).map(([k,p])=><option key={k} value={k}>{p.model??p.provider??k.replaceAll("_"," ")}</option>)}</select></label>
      {([["ratio",t("Формат кадра","Aspect ratio"),["9:16","16:9","1:1","adaptive"]],["resolution",t("Разрешение","Resolution"),["480p","720p","1080p","4K"]],["language",t("Язык промпта","Prompt language"),["ru","en"]],["music",t("Музыка","Music"),["unspecified","include","exclude"]],["captions",t("Субтитры","Captions"),["unspecified","include","exclude"]]] as const).map(([k,label,opts])=><label key={k}>{label}<select value={plan[k]} onChange={e=>change({...plan,[k]:e.target.value})}>{opts.map(o=><option key={o}>{o}</option>)}</select></label>)}</div>
      <ProjectMaterials key={planId} plan={plan} saved={saved?.plan} version={version}
        cast={cast} library={lib} lang={lang} t={t} position={position} select={setPosition}/>
      <div className="creative-row">{plan.shots.map((s,i)=><button key={s.scene_id??i} aria-pressed={position===i} onClick={()=>setPosition(i)}>{t("Кадр","Shot")} {i+1} · {s.duration}s</button>)}
        <button disabled={plan.shots.length>=20} onClick={()=>{setPosition(plan.shots.length);change({...plan,shots:[...plan.shots,shot()]})}}>{t("Добавить кадр","Add shot")}</button>
        <button disabled={!position} onClick={()=>moveShot(-1)}>{t("Переместить раньше","Move earlier")}</button>
        <button disabled={position===plan.shots.length-1} onClick={()=>moveShot(1)}>{t("Переместить позже","Move later")}</button>
        <button disabled={plan.shots.length===1} onClick={()=>{setPosition(0);change({...plan,shots:plan.shots.filter((_,i)=>i!==position)})}}>{t("Убрать кадр","Remove shot")}</button></div>
      <p className="creative-timing" aria-live="polite" aria-atomic="true">
        {validTimes ? <>
          <strong>{t(`Кадр ${position+1} из ${plan.shots.length}`, `Shot ${position+1} of ${plan.shots.length}`)}</strong>
          {" · "}{start}–{start+current.duration} {t("с","s")} · {t("всего", "total")} {total} {t("с","s")}
          {dailyHint && <> · {dailyHint}</>}
        </> : t("Длительность каждого кадра должна быть целым числом от 1 до 60 секунд.",
          "Set each shot to a whole number of seconds from 1 to 60.")}
      </p>
      <div className="creative-workbench">
      <div>
      <h2>{t("Настройки кадра", "Shot settings")} {position+1}</h2>
      <div className="creative-grid">{basicShotFields.map(key=>shotInput([key,shotFields[key]!]))}
      <label>{t("Длительность, с","Duration, s")}<input type="number" value={current.duration} min={1} max={60} onChange={e=>editShot({duration:Number(e.target.value)})}/></label>
      {timing && <p>{t("Рекомендуемая длительность движения","Suggested camera move duration")} {timing.min_s}–{timing.max_s} {t("с","s")}.{" "}
        <a href={cameraDurations.source}>Camera movement recipes by FXI Studio (fxi.studio)</a>,{" "}
        <a href={cameraDurations.license}>CC BY 4.0</a></p>}
      {(["camera","light","style","recipe"] as Kind[]).map(k=><label key={k}>{t(sections[k][0],sections[k][1])}
        <select ref={node=>{shotSelects.current[k]=node}} value={String(current[k as keyof Shot])} onChange={e=>editShot({[k]:e.target.value})}>
          {lib.cards.filter(c=>c.kind===k).map(c=><option value={c.id} key={c.id}>{c.name[lang]}</option>)}
        </select></label>)}</div>
      <details className="creative-advanced">
      <summary>{t("Профессиональные настройки кадра", "Advanced shot settings")}</summary>
      <div className="creative-grid">{Object.entries(shotFields).filter(([key])=>!basicShotFields.includes(key)).map(shotInput)}
        <label>{t("Фокусное расстояние, мм","Focal length, mm")}<input type="number" min={1} max={1000} value={current.lens_mm??""} onChange={e=>editShot({lens_mm:e.target.value?Number(e.target.value):null})}/></label>
        {plan.profile==="structured_previs" && <label><input type="checkbox" checked={!!current.sensor}
          onChange={e=>editShot({sensor:e.target.checked?"full_frame_spherical":null})}/>
          {t("Рассчитать угол обзора для сенсора 36 × 24 мм и сферического объектива","Calculate field of view for a 36 × 24 mm sensor and spherical lens")}</label>}
      </div>
      <StageEditor key={current.scene_id??position} shot={current} ratio={plan.ratio} second={!!plan.second_character}
        t={t} onChange={stage=>editShot({stage})}/>
      <DirectorControls settings={plan.director} direction={current.director} shotNumber={position+1}
        onSettings={director=>change({...plan,director})} onDirection={director=>editShot({director})} t={t}/>
      <p>{t("В библиотеке референс внешности задаёт облик героя, «Предмет» — внешний вид объекта, «Стиль» — визуальный подход. Для композиции задайте расстановку сцены или привязки крайних кадров.",
        "In the library, appearance references describe the character, Prop describes an object, and Style describes the visual treatment. Use stage placement or first and last frame bindings for composition.")}</p>
      {references.length>0&&<fieldset><legend>{t("Референсы выбранного кадра","References for this shot")}</legend>{current.bindings&&<button onClick={()=>editShot({bindings:null})}>{t("Использовать референсы выбранных персонажей","Use selected characters’ references")}</button>}{references.map(ref=><label key={ref.key}><input type="checkbox" checked={current.bindings?.includes(ref.key)??true} onChange={e=>{
        const keys=current.bindings??references.map(r=>r.key);editShot({bindings:e.target.checked?[...keys,ref.key]:keys.filter(k=>k!==ref.key)})
      }}/>{ref.label}</label>)}</fieldset>}
      </details>
      </div>
      <article className="creative-prompt">
      <h2>{t("Предпросмотр промпта","Prompt preview")}</h2>
      <dl className="creative-facts">
        {chosenWorkflow && <div><dt>{t("Шаблон", "Template")}</dt><dd>{chosenWorkflow.name[lang]}</dd></div>}
        <div><dt>{t("Формат", "Format")}</dt><dd>{plan.ratio} · {validTimes ? total + " " + t("с","s") : "—"}</dd></div>
        <div><dt>{t("Профиль вывода", "Output profile")}</dt><dd>{profile?.model??profile?.provider??plan.profile.replaceAll("_"," ")}</dd></div>
      </dl>
      {!compiled && canCompile && <p>{t("Соберите промпт, чтобы проверить, как параметры кадра попали в задание.",
        "Compile the prompt to check how the shot settings appear in the instructions.")}</p>}
      {!canCompile&&<p>{t("Для предпросмотра укажите название, цель, сохранённого персонажа, место и действие для каждого кадра.","Preview requires a title, goal, saved character, location and action for every shot.")}</p>}
      <div className="creative-row"><button className="creative-primary" disabled={!canCompile} onClick={()=>void act(()=>compile(false))}>{t("Собрать промпт","Compile prompt")}</button>
      <button disabled={!canCompile} onClick={()=>void act(()=>compile(true))}>{t("Сохранить раскадровку","Freeze storyboard")}</button></div>
      {frozen && saved && saved.compiled.document.duration_s!==15 &&
        <p>{t(`Версия v${version} сохранена. Для Daily нужен план на 15 с.`,
          `Saved v${version}. Daily requires a 15 s storyboard.`)}</p>}
      {version>0 && saved && plan===saved.plan && saved.compiled.document.duration_s===15 &&
        <Link to={accountPath(slug,"daily")+(plan.workflow ? "?" + new URLSearchParams({
          template:planId,version:String(version),plan_sha256:saved.compiled.sha256,
        }) : "")}>{t("Открыть Daily для запуска", "Open Daily to launch")}</Link>}
      {version>0 && saved && plan===saved.plan && !plan.workflow && saved.compiled.document.duration_s===15 &&
        <section className="creative-assignment" aria-label={t("Разовое задание","One-off assignment")}>
          <RecipeNotes compiled={saved.compiled} slug={slug} id={planId} version={version} t={t} />
          <Assignment key={planId+":"+version} slug={slug} project={{id:planId,version,digest:saved.compiled.sha256}}/>
        </section>}
      {compiled&&<><p>{t("Оценка стоимости провайдера неизвестна","Provider cost estimate unknown")} · SHA-256 <code>{compiled.sha256}</code></p>{promptShots.map(row=><section key={row.number} className={row.number===position+1?"creative-prompt__selected":undefined}><h3>{t("Кадр", "Shot")} {row.number} · {row.start_s}–{row.end_s} {t("с", "s")}</h3><p>{row.camera_status==="SUPPORTED_FOR_EXPORT"?t("Камера в данных раскадровки","Camera in storyboard data"):row.camera_status==="APPROXIMATED"?t("Камера задана текстом","Camera described in text"):row.camera_status==="UNVERIFIED"?t("Поддержка камеры не подтверждена","Camera control unverified"):t("Управление камерой недоступно","Camera controls unavailable")}</p>
        {row.camera_plan?.optics && <p>{t("Угол обзора, горизонталь × вертикаль","Field of view, horizontal × vertical")} · {row.camera_plan.optics.horizontal_fov_deg}° × {row.camera_plan.optics.vertical_fov_deg}°</p>}
        {row.warnings.map(w=><p key={w}>{warnings[w]?t(...warnings[w]!):w}</p>)}<pre>{row.prompt}</pre>
        {saved?.compiled.sha256===compiled.sha256 && supportsComfyShot(compiled,row) &&
          <button type="button" onClick={()=>{
            const request = comfyShotRequest(compiled,row,planId,version);
            exportFile(`comfy-shot-${row.number}-v${version}-${request.prompt_id}.json`,request);
            setMessage(t(
              `ID попытки в JSON: ${request.prompt_id}. Если после отправки нет ответа, проверьте историю ComfyUI по этому ID. Повторная отправка может запустить второй дубль.`,
              `Attempt ID in the JSON: ${request.prompt_id}. If submission receives no response, check ComfyUI history for this ID. Sending it again can start a second take.`
            ));
          }}>
            {t("Скачать запрос для локального ComfyUI · 5 с","Download local ComfyUI request · 5 s")}</button>}</section>)}
        <div className="creative-row"><button onClick={()=>void act(async()=>{await navigator.clipboard.writeText(compiled.document.shots.map(r=>r.prompt).join("\n\n"));setMessage(t("Скопировано","Copied"))})}>{t("Скопировать","Copy prompt")}</button>
        <button onClick={()=>exportFile("storyboard-"+compiled.sha256.slice(0,12)+".json",compiled)}>{t("Экспорт JSON","Export JSON")}</button></div></>}
      </article>
      </div>
      {compiled && saved && <ShotRevisionPreview saved={saved.compiled} preview={compiled} version={version} planId={planId} t={t}/>}
      </fieldset>}
    <p role="status">{message}</p></>}
  </section>
}

export function CreativeLibrary(){
  const {slug,account}=useCurrentAccount();
  return slug && account ? <Studio key={account.id+":"+slug} slug={slug}/>:null;
}
