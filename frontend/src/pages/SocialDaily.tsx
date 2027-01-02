import { useRef, useState } from "react";
import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import { Badge, Button, Card, Field } from "../components/primitives";
import { ErrorState } from "../components/states";
import { accountPath, useCurrentAccount } from "../layout/AccountContext";
import type { Compiled, Revision } from "../creative/types";
import { binding, socialPath, type Master, type MasterBinding } from "./socialTypes";
import { useLocalCopy } from "./socialTools";
import { detailProfile, previewProfile, wanDimensions, type WanProfile } from "./wanProfile";
import { DailyStoryWorkflow } from "./DailyStoryWorkflow";
import { DailySourceImport } from "./DailySourceImport";
import { DailyAssembly, type PreparedSource } from "./DailyAssembly";
import { DailyScriptProposal } from "./DailyScriptProposal";
import { DailyEpisodes } from "./DailyEpisodes";
import { DailyPartnerBanner, validBanner, type BannerDraft, type BannerGrant } from "./DailyPartnerBanner";
import { DailyTemplateLaunch, templateCheckKey, templateSelection } from "./DailyTemplateLaunch";

type Rehearsal={kind:"AFFILIATE";program:"VK_ADBLOGGER_OZON";mode:"LOCAL_REHEARSAL"} |
  {kind:"OWN_PRODUCT";program:"OWN_ARTWORK";mode:"LOCAL_REHEARSAL";product_sha256:string;max_external_cost_usd_micros:0};
type AutoPolicy={monetization?:Rehearsal;continuity?:"wan-linked/1"|"wan-linked/2"|"wan-linked/3"|"wan-linked/4";writer_seed?:number;wan_profile?:WanProfile;rights:"OWN"|"LICENSED";evidence:string;captions:boolean;partner_banner:BannerGrant|null};
type AutoDraft=Omit<AutoPolicy,"partner_banner">&{partner_banner:BannerDraft|null};
type DailyProfile={version:number;plan_id:string;plan_version:number;local_time:string;second_local_time?:string|null;enabled:boolean;timezone:string;topics:string[];
  automation?:AutoPolicy|null};
type Story={id:string;version:number;name:string;duration_s:number};
type SourceRun={id:string; title:string; state:string;source_sha256?:string};
type CardPin={version:number;sha256:string;name?:{ru:string;en:string}};
type Entry={id:string;day:string;slot?:number;scheduled_at:string;plan_name:string;character_name:string;scenario:string;stage:string;
  run_result?:{id:string;state:string;outcome_code:string|null;clip_min_ms:number|null}|null;
  job_id:string|null;job_state:string|null;preview_sha256:string|null;run_id:string|null;master:MasterBinding|null;
  candidate_runs:SourceRun[];source_mode:"PREVIEW"|"OPERATOR"|"WHOLE"|null;plan_id:string;plan_version:number;plan_sha256:string;
  brief?:{frozen_episode?:boolean;story_workflow?:{version:number;sha256:string};monetization?:Rehearsal;launch_origin?:string;cast:{id:string;version:number;name:string}[];cards?:Record<string,CardPin>;shots:{scene:string;action:string;camera:string;light:string;style:string;start_s:number;end_s:number}[]}};
interface Daily {timezone:string; profile:DailyProfile|null; plan_options:Story[];entries:Entry[];source_runs:SourceRun[];current_clip_min_ms?:number|null}
type Send=(path:string,method:"PUT"|"POST",body:unknown)=>void;
type Pin={entry:Entry; selected:MasterBinding};
type Update={path:string; method:"PUT"|"POST"; body:unknown; pin?:Pin};
const dailyPath=(slug:string)=>socialPath(slug)+"/daily";
const dateInput=(zone:string)=>new Intl.DateTimeFormat("sv-SE",{timeZone:zone,year:"numeric",month:"2-digit",day:"2-digit"}).format(new Date());

function completeBinding(m:MasterBinding) {
  return [m.item_id,m.edit_id,m.decision_id,m.artifact_id].every(id=>typeof id==="string" && id.length>0) &&
    typeof m.sha256==="string" && /^[a-f0-9]{64}$/.test(m.sha256) &&
    Number.isSafeInteger(m.rights_version) && m.rights_version>0;
}

function confirmsSelection(entry:Entry, pin:Pin) {
  return entry.run_id===pin.entry.run_id && entry.stage==="MASTER_BOUND" && !!entry.master &&
    JSON.stringify(binding(entry.master))===JSON.stringify(pin.selected);
}

function textEpisodeIssue({ document }: Compiled) {
  const {plan, shots} = document;
  if (shots.some(shot => shot.references?.length || shot.operation !== "direct")) return "sources";
  if (plan.language !== "ru" || plan.ratio !== "9:16" || shots.length !== 3 ||
      shots.some(shot => shot.end_s - shot.start_s !== 5) ||
      document.character?.payload.person !== "fictional" || document.second_character) return "structure";
  return null;
}

export function SocialDaily({slug,masters,dedicated=false}:{slug:string;masters:Master[];dedicated?:boolean}) {
  const t=useLocalCopy(), [open,setOpen]=useState(false);
  const {account,accountsStatus}=useCurrentAccount();
  if(accountsStatus!=="success" || !account?.id || account.slug!==slug) return null;
  const daily=<AccountDaily key={account.id} accountId={account.id} slug={slug} masters={masters} dedicated={dedicated}/>;
  if(dedicated) return daily;
  return <Card title={t("Ежедневная подготовка","Daily production")}><details onToggle={e=>setOpen(e.currentTarget.open)}>
    <summary>{t("Профиль, задания и передача в Review","Profile, assignments and Review handoff")}</summary>
    {open && daily}</details></Card>;
}

function AccountDaily({accountId,slug,masters,dedicated}:{accountId:string;slug:string;masters:Master[];dedicated:boolean}) {
  const t=useLocalCopy(), cache=useQueryClient(), key=["social-daily",slug], root=dailyPath(slug);
  const [params,setParams]=useSearchParams();
  const fromTemplate=dedicated && params.has("template");
  const selectedTemplate=fromTemplate ? templateSelection(params) : null;
  const q=useQuery({queryKey:key,queryFn:({signal})=>api<Daily>(root,"GET",undefined,{signal}),
    retry:false,refetchOnMount:"always",refetchInterval:10000});
  const pinned=q.isSuccess && q.isFetchedAfterMount ? q.data.profile : null;
  const template=useQuery({
    queryKey:["daily-launch-template",slug,pinned?.plan_id,pinned?.plan_version],
    enabled:!fromTemplate && !!pinned && (dedicated || !!pinned.automation), retry:false,
    queryFn:({signal})=>api<Revision<Compiled>>("/api/accounts/"+encodeURIComponent(slug)+"/creative-library/documents/plan/"+
      encodeURIComponent(pinned!.plan_id)+"?version="+pinned!.plan_version,"GET",undefined,{signal}),
  });
  const lock=useRef(false);
  const mutation=useMutation({retry:false,
    mutationFn:(op:Update)=>api(root+op.path,op.method,op.body),
    onSettled:async(_result,_error,op)=>{
      try {
        const entry=op.pin?.entry;
        const check=entry && {queryKey:templateCheckKey(root,entry,entry.day),exact:true};
        // After a date change the first read can predate the POST and still have no cached entry.
        // Discard that in-flight read before invalidating, or React Query may reuse its response.
        if(check) await Promise.all([cache.cancelQueries(check),cache.cancelQueries({queryKey:key,exact:true})]);
        await Promise.all([
          cache.invalidateQueries({queryKey:key,exact:true}),
          cache.invalidateQueries({queryKey:["daily-episodes",root]}),
          check && cache.invalidateQueries(check),
        ]);
      } finally {lock.current=false;}
    }});
  const [day,setDay]=useState("");
  if(q.isError) return <ErrorState error={q.error} onRetry={()=>void q.refetch()}/>;
  if(!q.data || !q.isFetchedAfterMount) return <p role="status">{t("Загрузка…","Loading…")}</p>;
  const data=q.data, busy=mutation.isPending;
  const failedPin=mutation.isError ? mutation.variables.pin : undefined;
  const submit=(op:Update)=>{if(lock.current) return;lock.current=true;mutation.mutate(op);};
  const send:Send=(path,method,body)=>submit({path,method,body});
  const bind=({entry,selected}:Pin)=>submit({
    path:"/entries/"+encodeURIComponent(entry.id)+"/bind-master", method:"POST", pin:{entry,selected},
    body:{...selected,...(entry.master?{expected_previous:binding(entry.master)}:{})},
  });
  const localDay=day||dateInput(data.timezone);
  const saved = data.profile;
  const automatic = Boolean(saved?.automation);
  const issue = automatic && template.data ? textEpisodeIssue(template.data.payload) : null;
  const launchBlocked = automatic && (!template.isSuccess || !!issue);
  const profile = <ProfileEditor data={data} accountId={accountId} slug={slug} send={send} busy={busy}/>;
  const schedule = <div className="stack-sm">
    <div className="daily-schedule" role="group" aria-label={t("Сохранённое расписание", "Saved schedule")}>
      <Badge tone={saved?.enabled ? "ok" : "neutral"}>
        {saved?.enabled ? t("Расписание включено", "Schedule enabled") : saved ? t("Приостановлено", "Paused") : t("Профиль не настроен", "Profile needs setup")}
      </Badge>
      {saved && <p><strong className="mono">{saved.local_time}{saved.second_local_time && " / "+saved.second_local_time}</strong> · {data.timezone}</p>}
      {saved?.automation?.monetization ? <p>{t(
        "Репетиция до Review. Два выпуска по расписанию. Разовый запуск относится к первому выпуску. Публикация заблокирована.",
        "Review-only rehearsal. Two scheduled episodes. A one-off run targets the first slot. Publishing is blocked.")}</p> :
      !launchBlocked && <p className="muted">{automatic
        ? t("Выпуск готовится до ручной проверки в Review. Выберите дату для разового запуска.", "An episode runs through to human review. Select a date to run it once.")
        : saved ? t("Выберите дату задания.", "Select a production day.")
        : t("Сохраните профиль с раскадровкой и временем, затем подготовьте задание на выбранную дату.", "Save a storyboard and time in the profile, then prepare an assignment for the selected date.")}</p>}
    </div>
    {saved && (dedicated || automatic) && <div className="daily-launch-facts">
      <dl aria-label={t("Задание к запуску", "Episode to launch")}>
        {template.data && <div><dt>{t("Раскадровка", "Storyboard")}</dt><dd>{template.data.payload.document.plan.name} · v{template.data.version}</dd></div>}
        <div><dt>{t("Формат и длительность", "Format and length")}</dt><dd>{template.data
          ? `${template.data.payload.document.plan.ratio} · ${template.data.payload.document.duration_s} ${t("с","s")}`
          : template.isError ? t("Не удалось прочитать", "Could not load") : t("Загрузка…", "Loading…")}</dd></div>
        <div><dt>{t("Исполнитель сцен", "Scene generator")}</dt><dd>{automatic
          ? t("Локальный ComfyUI · Wan", "Local ComfyUI · Wan") + " · " + wanDimensions(saved?.automation?.wan_profile) : t("Выбираете при сборке", "Chosen during assembly")}</dd></div>
      </dl>
      {issue && <div id="daily-launch-blocker" role="status" className="daily-launch-blocker">
        <p>{issue === "sources"
          ? t("У раскадровки есть референсы или особый режим сцены. Wan в автоматическом Daily принимает только текст.",
            "This storyboard uses references or a special shot mode. Wan in automatic Daily only accepts text.")
          : t("Для автоматического запуска нужны 9:16, русский язык, один вымышленный персонаж и три сцены по 5 секунд.",
            "Automatic episodes require 9:16, Russian, one fictional character and three five-second shots.")}</p>
        <p>{t("Чтобы собрать выпуск из выбранных дублей, выключите автоматическую сборку в профиле, сохраните его и подготовьте задание.",
          "To assemble an episode from selected takes, turn off automatic assembly in the profile, save it and prepare an assignment.")}</p>
        <p><a href="#daily-automatic">{t("К настройке автоматической сборки", "Go to automatic assembly setting")}</a></p>
      </div>}
      {template.isError && <p><Button variant="ghost" onClick={()=>void template.refetch()}>
        {t("Повторить загрузку раскадровки", "Retry loading storyboard")}</Button></p>}
      {automatic && !issue && <p className="muted">{t("llama.cpp пишет новый сценарий. Wan генерирует сцены по тексту, Piper озвучивает выпуск.",
        "llama.cpp writes a new script. Wan generates shots from text and Piper narrates the episode.")}</p>}
      {!automatic && <p className="muted">{t("Подготовьте задание, чтобы выбрать дубли и озвучить реплики из раскадровки.",
        "Prepare an assignment to select takes and voice the saved storyboard dialogue.")}</p>}
    </div>}
    <div className="social-controls"><Field label={t("Дата задания","Production day")+" · "+data.timezone} htmlFor="daily-date">
      <input id="daily-date" className="input" type="date" value={localDay} onChange={e=>setDay(e.target.value)}/></Field>
      <Button variant="primary" disabled={busy||!saved?.enabled||!localDay||launchBlocked}
        aria-describedby={issue ? "daily-launch-blocker" : undefined} onClick={()=>send(automatic?"/episodes":"/prepare",
        "POST",{day:localDay,expected_version:saved?.version})}>
        {automatic?t("Создать выпуск","Create episode"):t("Подготовить задание","Prepare assignment")}</Button></div>
    {saved?.enabled && saved.automation?.monetization?.kind==="OWN_PRODUCT" &&
      <DailyStoryWorkflow key={root+":"+saved.version} root={root} profileVersion={saved.version}
        busy={busy||launchBlocked} day={localDay}
        onLaunch={digest=>send("/episodes","POST",{day:localDay,expected_version:saved.version,workflow_sha256:digest})}/>}
    <div role="status">
      {mutation.isSuccess && t("Состояние сохранено.","Saved.")}
      {mutation.isError && !data.entries.some(e=>e.id===failedPin?.entry.id) && t("Проверьте актуальную версию, права и дату перед повторной попыткой.",
        "Check the current version, rights and date before trying again.")}
    </div>
    <DailyEpisodes root={root} slug={slug} automatic={automatic} launchBlocked={launchBlocked}/>
    {!automatic && !data.entries.length && <p className="muted">{t("Для этого аккаунта пока нет ежедневных заданий.","This account has no daily assignments yet.")}</p>}
  </div>;
  const focused=dedicated?params.get("entry"):null;
  const rows=focused?[...data.entries].sort((a,b)=>Number(b.id===focused)-Number(a.id===focused)):data.entries;
  const renderEntry = (e:Entry) => <li key={e.id} id={"daily-entry-"+e.id} tabIndex={-1}>
    {e.brief?.story_workflow && <p className="mono">{t("Шаблон выпуска", "Episode template")} · v{e.brief.story_workflow.version} · {e.brief.story_workflow.sha256.slice(0,16)}</p>}
    {e.id===focused&&<strong>{t("Выбранное задание","Selected assignment")}</strong>}<DailyEntry entry={e} slug={slug}
    sources={data.source_runs ?? []} masters={masters} send={send} busy={busy} clipMinimum={data.current_clip_min_ms}
    bind={bind} failedPin={failedPin?.entry.id===e.id ? failedPin : undefined}/>
  </li>;
  if(fromTemplate)return <div className="stack social-daily">
    <Link to={accountPath(slug,"daily")}>{t("Открыть обычный Daily","Open the Daily workspace")}</Link>
    {selectedTemplate ? <DailyTemplateLaunch<Entry> key={slug+":"+selectedTemplate.plan_id+":"+selectedTemplate.plan_version}
      root={root} selection={selectedTemplate} timezone={data.timezone} day={params.get("day")??dateInput(data.timezone)}
      setDay={day=>setParams(current=>{const next=new URLSearchParams(current);next.set("day",day);return next;},{replace:true})}
      onPrepared={()=>cache.invalidateQueries({queryKey:key,exact:true})} renderEntry={renderEntry}/>
      : <p role="alert">{t("Откройте Daily из сохранённой версии шаблона.","Open Daily from a saved template version.")}</p>}
  </div>;
  return <div className="stack social-daily">
    {dedicated ? <div className="social-grid">
      <Card title={t("Подготовка задания", "Assignment")}>{schedule}</Card>
      <Card title={t("Профиль выпусков", "Daily profile")}>{profile}</Card>
    </div> : <>{profile}{schedule}</>}
    {rows.length > 0 && <ul className="social-list">{rows.map(renderEntry)}</ul>}
  </div>;
}

type ProfileInput={topics?:string;time?:string};

function ProfileEditor({data,accountId,slug,send,busy}:{data:Daily;accountId:string;slug:string;send:Send;busy:boolean}) {
  const t=useLocalCopy(), cache=useQueryClient();
  const saved=data.profile;
  const uploadLock=useRef(false);
  const [uploading,setUploading]=useState(false), [uploadError,setUploadError]=useState(false);
  const initial={second:saved?.second_local_time??"",expected_version:saved?.version??0,choice:saved?saved.plan_id+"@"+saved.plan_version:"",time:saved?.local_time??"09:00",
    enabled:saved?.enabled??false,topics:(saved?.topics??[]).join("\n"), automation:(saved?.automation??null) as AutoDraft|null};
  // Only edits to these two fields may survive a remount. Start every permission, plan
  // and automation setting from the freshly read profile, never from a previous form.
  const inputKey=["daily-profile-input",accountId,slug,initial.expected_version,data.timezone];
  const [draft,setDraft]=useState<typeof initial|null>(()=>{
    const input=cache.getQueryData<ProfileInput>(inputKey);
    return input ? {...initial,topics:input.topics??initial.topics,time:input.time??initial.time} : null;
  });
  const same=!draft || (draft.choice===initial.choice && draft.time===initial.time && draft.second===initial.second && draft.enabled===initial.enabled &&
    draft.topics===initial.topics && JSON.stringify(draft.automation)===JSON.stringify(initial.automation) &&
    !draft.automation?.partner_banner?.file);
  const values=same ? initial : draft, story=data.plan_options.find(p=>p.id+"@"+p.version===values.choice);
  const stale=values.expected_version!==initial.expected_version;
  function editInput(change:ProfileInput) {
    const next={...values,...change};
    setDraft(next);
    if(stale)return;
    const input:ProfileInput={};
    if(next.time!==initial.time)input.time=next.time;
    if(next.topics!==initial.topics)input.topics=next.topics;
    if(Object.keys(input).length)cache.setQueryData(inputKey,input);
    else cache.removeQueries({queryKey:inputKey,exact:true});
  }
  const topics=values.topics.split("\n").map(v=>v.trim()).filter(Boolean);
  const valid=topics.length<=31 && topics.every(v=>v.length<=120) && new Set(topics.map(v=>v.toLowerCase())).size===topics.length;
  const policy=values.automation;
  const seed=policy?.writer_seed;
  const seedValid=seed===undefined || (Number.isInteger(seed) && seed>=0 && seed<=2147483647);
  const own=policy?.monetization?.kind==="OWN_PRODUCT";
  const pairValid=!policy?.monetization || (!!values.second && !!values.time &&
    (own ? values.second!==values.time : values.second>values.time) && topics.length>=2 &&
    new Set(topics.map(v=>v.normalize("NFKC").toLowerCase().replace(/[^\p{L}\p{N}]/gu,"")).filter(Boolean)).size===topics.length);
  const grantValid=!own || (policy?.rights==="OWN" && policy.partner_banner?.rights==="OWN");
  const policyValid=!policy || (pairValid && grantValid && seedValid && (!policy.continuity || topics.length>0) && !!policy.evidence.trim() && validBanner(policy.partner_banner));
  return <form className="stack-sm" onSubmit={async e=>{
    e.preventDefault();if(!story||busy||stale||same||!valid||!policyValid||uploadLock.current)return;
    uploadLock.current=true;setUploading(true);setUploadError(false);
    try {
      let automation: AutoPolicy|null=null;
      if (policy) {
        const banner=policy.partner_banner;
        let partner_banner:BannerGrant|null=null;
        if (banner) {
          const {file,digest:savedDigest,...grant}=banner;
          const digest=file ? (await api<{digest:string}>("/api/accounts/"+encodeURIComponent(slug)+
            "/creative-library/references?media=image&rights="+grant.rights,"POST",undefined,{raw:file})).digest : savedDigest;
          if (!digest) throw new Error("Missing banner digest");
          partner_banner={...grant,digest};
        }
        automation={...policy,partner_banner};
        if (automation.monetization?.kind==="OWN_PRODUCT" && partner_banner) {
          automation.monetization={...automation.monetization,product_sha256:partner_banner.digest};
        }
      }
      send("/profile","PUT",{expected_version:values.expected_version,plan_id:story.id,plan_version:story.version,
        local_time:values.time,enabled:values.enabled,topics,automation,
        ...(policy?.monetization ? {second_local_time:values.second} : saved?.second_local_time ? {second_local_time:null} : {})});
    } catch {setUploadError(true);}
    finally {uploadLock.current=false;setUploading(false);}
  }}>
    {data.plan_options.length===0 && <p>{t("Нужна сохранённая 15-секундная раскадровка с персонажем.","Save a 15-second storyboard with a character first.")}
      {" "}<Link to={accountPath(slug,"creative-library")}>{t("Открыть творческую библиотеку","Open Creative Library")}</Link></p>}
    <Field htmlFor="daily-plan" label={t("Версия раскадровки","Storyboard version")}><select className="input" id="daily-plan"
      value={values.choice} onChange={e=>setDraft({...values,choice:e.target.value})}><option value="">{t("Выберите версию","Select a version")}</option>
      {data.plan_options.map(s=><option key={s.id+"@"+s.version} value={s.id+"@"+s.version}>{s.name} · v{s.version} · {s.duration_s} s</option>)}</select></Field>
    <Field htmlFor="daily-hour" label={t("Время подготовки","Production time")+" · "+data.timezone}><input className="input"
      type="time" id="daily-hour" value={values.time} onChange={e=>editInput({time:e.target.value})}/></Field>
    <label><input type="checkbox" checked={values.enabled} onChange={e=>setDraft({...values,enabled:e.target.checked})}/> {t("Включить подготовку заданий","Enable daily assignments")}</label>
    <label><input id="daily-automatic" type="checkbox" checked={!!policy} onChange={e=>setDraft({...values,automation:e.target.checked ?
        {rights:"OWN",evidence:"",captions:true,partner_banner:null} : null})}/>
      {t("Автоматически собирать выпуск до Review","Build the episode automatically through Review")}</label>
    {policy && <fieldset className="stack-sm daily-profile-fields" disabled={uploading||busy}>
      <legend>{t("Локальная подготовка выпуска","Local episode production")}</legend>
      <p>{t("Русский шаблон, один вымышленный персонаж, три сцены по 5 с. Используются настроенные локальные llama.cpp, Piper и ComfyUI.",
        "Use a Russian template with one fictional character and three five-second shots. Requires local llama.cpp, Piper and ComfyUI.")}</p>
      <Field htmlFor="daily-strategy" label={t("Способ заработка","Monetization")}>
        <select id="daily-strategy" className="input" value={policy.monetization?.program ?? ""}
          onChange={event=>{
            const updated={...policy};
            if (event.target.value) {
              updated.continuity="wan-linked/4";
              updated.wan_profile=detailProfile;
              updated.monetization=event.target.value==="OWN_ARTWORK"
                ? {kind:"OWN_PRODUCT",program:"OWN_ARTWORK",mode:"LOCAL_REHEARSAL",product_sha256:"",max_external_cost_usd_micros:0}
                : {kind:"AFFILIATE",program:"VK_ADBLOGGER_OZON",mode:"LOCAL_REHEARSAL"};
            } else {
              delete updated.monetization;
            }
            setDraft({...values,automation:updated,second:updated.monetization ? values.second||"18:00" : ""});
          }}>
          <option value="">{t("Без программы","No program")}</option>
          <option value="OWN_ARTWORK">{t("Свой продукт · авторский PNG","Own product · original PNG")}</option>
          <option value="VK_ADBLOGGER_OZON">{t("VK + Ozon Шопсы · локальная репетиция","VK + Ozon Shops · local rehearsal")}</option>
        </select>
      </Field>
      {policy.monetization && <>
        {own ? <p>{t("Загрузите свой цифровой продукт в поле PNG-баннера ниже и задайте две темы по его мотивам. Оба выпуска покажут один файл. Расход на внешние API — 0 USD. Только Review и экспорт.",
          "Upload your original digital product as the PNG banner below. Give two story ideas based on the artwork. Both episodes show the same file. External budget 0 USD. Review and export only.")}</p> :
        <p>{t("Два выпуска до Review на локальном Wan. Введите разные темы без рекламы и используйте только свой тестовый макет. Товар, ссылки и выплаты не подключены. Публикация заблокирована.",
          "Two episodes to Review with local Wan. Use distinct non-commercial topics and your own sample artwork. No product, links, payouts or publishing.")}</p>}
        {!grantValid && <p role="alert">{t("Укажите собственные права на выпуск и PNG.","Confirm ownership of the episode and PNG.")}</p>}
        <Field htmlFor="daily-second-hour" label={t("Второй выпуск","Second episode")+" · "+data.timezone}>
          <input id="daily-second-hour" type="time" className="input" value={values.second} onChange={e=>setDraft({...values,second:e.target.value})}/>
        </Field>
        {!pairValid && <p role="alert">{own ? t("Укажите две разные темы и два разных времени.","Enter two different topics and times.") : t("Укажите две разные темы и второе время позже первого.","Enter at least two distinct topics and set the second time later than the first.")}</p>}
      </>}
      <Field htmlFor="daily-wan" label={t("Профиль Wan для всех сцен","Wan profile for all scenes")}>
        <select id="daily-wan" disabled={!!policy.monetization} className="input" value={policy.continuity ?? policy.wan_profile ?? previewProfile} aria-describedby="daily-wan-help"
          onChange={event => {
            const updated = {...policy};
            const value = event.target.value;
            if (value !== "wan-linked/2" && value !== "wan-linked/3" && value !== "wan-linked/4") delete updated.writer_seed;
            if (value === "wan-linked/1" || value === "wan-linked/2" || value === "wan-linked/3" || value === "wan-linked/4") updated.continuity = value;
            else delete updated.continuity;
            if (event.target.value !== previewProfile) updated.wan_profile = detailProfile;
            else delete updated.wan_profile;
            setDraft({...values,automation:updated});
          }}>
          <option value={previewProfile}>{t("Быстрое превью · 144 × 256 · 4 шага","Fast preview · 144 × 256 · 4 steps")}</option>
          <option value="wan-linked/4">{t("Связанные сцены · плавное движение и проверка речи · 288 × 512", "Connected shots · smooth motion and speech check · 288 × 512")}</option>
          <option value="wan-linked/3">{t("Связанные сцены · движение и дикция · 288 × 512", "Connected shots · motion and diction · 288 × 512")}</option>
          <option value="wan-linked/2">{t("Связанные сцены · чёткая речь и стабильный объект · 288 × 512", "Connected shots · clear speech and steady subject · 288 × 512")}</option>
          <option value="wan-linked/1">{t("Связанные сцены по теме · 288 × 512", "Connected shots from a topic · 288 × 512")}</option>
          <option value={detailProfile}>{t("Больше деталей · 288 × 512 · 16 шагов","More detail · 288 × 512 · 16 steps")}</option>
        </select>
      </Field>
      <p className="muted" id="daily-wan-help">
        {policy.continuity ? t(
          "Qwen пишет новый сюжет на тему дня. Из раскадровки берутся формат и голос. Wan использует кадры самого выпуска для связи сцен. Нужен запуск Factory.exe с локальной GPU, без загруженных референсов.",
          "Qwen writes a new story from the day’s topic. The storyboard supplies timing and voice. Wan uses frames from this episode to connect shots. Start Factory.exe with local GPU and use a storyboard without reference uploads."
        ) : t("Это размер исходных дублей. Детальные сцены требуют больше времени и видеопамяти. Меняйте профиль после окончания текущего выпуска.",
          "These are source take dimensions. More detail needs more time and VRAM. Change profiles after the current episode finishes.")}
      </p>
      {policy.continuity==="wan-linked/4" && <p className="muted">{t(
        "Сначала Piper проверит длину реплик. Если Денис говорит дольше 5 секунд, он повторит реплику в обычном темпе. При монтаже FFmpeg добавит промежуточные кадры внутри каждой сцены с 5 до 24 кадр/с. В Review проверьте контуры движущихся предметов.",
        "Piper checks each line before video generation. If a line by Denis exceeds five seconds, Piper retries it at normal speed. FFmpeg interpolates each shot from 5 to 24 fps. Check moving edges in Review."
      )}</p>}
      {policy.continuity==="wan-linked/3" && <p className="muted">{t(
        "Wan получает больше свободы для движения. Подсказки для сложных слов меняют только озвучку голосом Дениса. В Review проверьте речь и детали объекта.",
        "Wan has more freedom to move the subject. Pronunciation hints affect only the Denis voice. Check speech and subject details in Review."
      )}</p>}
      {(policy.continuity==="wan-linked/2" || policy.continuity==="wan-linked/3" || policy.continuity==="wan-linked/4") && <details>
        <summary>{t("Повторяемость сценария Qwen", "Reproducing a Qwen script")}</summary>
        <Field htmlFor="daily-writer-seed" label={t("Seed Qwen для сравнения · необязательно", "Qwen seed for comparison · optional")}>
          <input className="input" type="number" id="daily-writer-seed" min={0} max={2147483647} step={1}
            value={policy.writer_seed ?? ""} onChange={event=>{
              const updated={...policy};
              if (event.target.value==="") delete updated.writer_seed;
              else updated.writer_seed=event.target.valueAsNumber;
              setDraft({...values,automation:updated});
            }}/>
        </Field>
        <p className="muted">{t("Для обычного расписания оставьте пустым. Число сохраняется для следующих выпусков. Тема, дата и версия модели тоже влияют на текст.",
          "Leave empty for regular scheduling. A number stays in effect for future episodes. The topic, date and model version also affect the text.")}</p>
      </details>}
      <label>{t("Права на монтаж","Editing rights")} <select className="input" value={policy.rights}
        onChange={e=>setDraft({...values,automation:{...policy,rights:e.target.value as AutoPolicy["rights"]}})}>
        <option value="OWN">{t("Собственные материалы","Owned materials")}</option>
        <option value="LICENSED">{t("По лицензии","Licensed")}</option></select></label>
      <label>{t("Основание для локального выпуска","Permission for local episode production")}
        <input className="input" maxLength={300} value={policy.evidence} onChange={e=>setDraft({...values,automation:{...policy,evidence:e.target.value}})}/></label>
      <label><input type="checkbox" checked={policy.captions}
        onChange={e=>setDraft({...values,automation:{...policy,captions:e.target.checked}})}/>{t("Добавить субтитры","Add subtitles")}</label>
      <DailyPartnerBanner editLayers={!!policy.monetization || !!policy.partner_banner?.motion || !!policy.partner_banner?.width_percent} value={policy.partner_banner} disabled={uploading||busy}
        onChange={partner_banner=>setDraft({...values,automation:{...policy,partner_banner}})}/>
    </fieldset>}
    <Field htmlFor="daily-topics" label={t("Темы по очереди, по одной на строку","Rotating topics, one per line")}>
      <textarea className="input" id="daily-topics" rows={2} value={values.topics} onChange={e=>editInput({topics:e.target.value})}/></Field>
    {policy?.continuity && !topics.length && <p role="alert">{t("Укажите хотя бы одну тему выпуска.", "Enter at least one episode topic.")}</p>}
    {!valid && <p role="alert">{t("До 31 уникальной темы, не более 120 знаков каждая.","Use up to 31 unique topics of 120 characters each.")}</p>}
    {uploadError && <p role="alert">{t("Не удалось сохранить баннер.","Could not save the banner.")}</p>}
    <div className="btn-row"><Button type="submit" disabled={busy||uploading||!story||!values.time||!!stale||same||!valid||!policyValid}>{t("Сохранить профиль","Save profile")}</Button>
      {!!stale && <Button type="button" onClick={()=>setDraft(null)}>{t("Загрузить сохранённый профиль","Load saved profile")}</Button>}</div>
  </form>;
}

function DailyEntry({entry:e,slug,sources,masters,send,busy,clipMinimum,bind,failedPin}:{
  entry:Entry;slug:string;sources:SourceRun[];masters:Master[];send:Send;busy:boolean;clipMinimum?:number|null;
  bind:(pin:Pin)=>void;failedPin?:Pin;
}) {
  const t=useLocalCopy(), [choice,setChoice]=useState(""),[confirmed,setConfirmed]=useState(false),[selected,setSelected]=useState("");
  const [prepared,setPrepared]=useState<PreparedSource>(), [occupied,setOccupied]=useState(false);
  const path="/entries/"+encodeURIComponent(e.id);
  const localTemplate=e.brief?.launch_origin==="LOCAL_TEMPLATE";
  const retryPreview=!!e.job_id&&["CANCELLED","FAILED","DEAD_LETTER"].includes(e.job_state??"");
  const matches=e.candidate_runs??[];
  const candidates=[...matches,...sources.filter(s=>!matches.some(m=>m.id===s.id))];
  const source=candidates.find(v=>v.id+"@"+(v.source_sha256??e.preview_sha256)===choice);
  const exact=!!source&&matches.some(v=>v.id===source.id);
  const run = e.run_result?.id === e.run_id ? e.run_result : null;
  const failed = run?.state === "FAILED";
  const noCandidates = failed && run.outcome_code === "NO_ELIGIBLE_CANDIDATES";
  const canOpenReview = !!e.run_id && (!run || run.state === "COMPLETED");
  const inRun=masters.filter(m=>e.run_id&&m.run_id===e.run_id&&completeBinding(m));
  const previous=e.master?JSON.stringify(binding(e.master)):"";
  const masterChoices=inRun.filter(m=>JSON.stringify(binding(m))!==previous);
  const selection=(m:Master)=>previous+"|"+JSON.stringify(binding(m));
  const master=masterChoices.find(m=>selection(m)===selected);
  const names:Record<string,string>={PLANNED:t("Подготовлено","Planned"),PREVIEW_READY:t("Тестовое видео готово","Mock preview ready"),
    IN_REVIEW:t("Прогон привязан","Run linked"),MASTER_BOUND:t("Сохранено решение Review","Review decision pinned")};
  const cards=e.brief?.cards??{};
  function cardName(id:string) {
    const label=cards[id]?.name;
    return label?t(label.ru,label.en)||id:id;
  }
  return <div className="stack-sm"><strong>{e.day} · {e.plan_name}</strong>
    {e.brief?.monetization && <Badge tone="neutral">{t("Репетиция · только Review · выпуск ","Rehearsal · Review only · slot ")}{e.slot}</Badge>}<span>{names[e.stage]??e.stage}</span>
    <p>{e.character_name} · {e.scenario}</p>
    {e.brief && <details><summary>{t("Состав задания","Assignment details")} · v{e.plan_version}</summary>
      <p>{e.brief.cast.map(actor=>actor.name+" · v"+actor.version).join(", ")}</p>
      <ol>{e.brief.shots.map((shot,index)=><li key={index}>{shot.start_s}–{shot.end_s} s · {shot.scene}
        <p>{shot.action}</p><small>{[shot.camera,shot.light,shot.style].map(cardName).join(" · ")}</small></li>)}</ol>
      {Object.keys(cards).length>0 && <details><summary>{t("Закреплённые версии карточек","Pinned card versions")}</summary>
        <ul>{Object.entries(cards).map(([id,pin])=><li key={id}>{cardName(id)} · v{pin.version}
          <p><code>{id}</code></p><code>{pin.sha256}</code></li>)}</ul></details>}</details>}
    {e.brief?.story_workflow && <a download href={dailyPath(slug)+path+"/project-context.json"}>
      {e.brief.frozen_episode
         ? t("Скачать контекст выпуска (JSON)", "Download episode context (JSON)")
         : t("Скачать контекст шаблона до генерации (JSON)", "Download template context before generation (JSON)")}
    </a>}
    <a download href={dailyPath(slug)+path+"/production.json"}>
      {t("Скачать постановочное задание (JSON)","Download production directions (JSON)")}</a>
    <DailyAssembly root={dailyPath(slug)+path} slug={slug} localTemplate={localTemplate}
      canReview={e.source_mode==="WHOLE"||(!e.run_id&&!occupied&&!prepared)}
      canUse={!localTemplate&&!e.run_id&&!occupied&&!prepared} onUse={setPrepared}/>
    {!localTemplate && <DailyScriptProposal root={dailyPath(slug)+path} slug={slug}/>}
    {!localTemplate && !e.run_id && <DailySourceImport key={slug+":"+e.id+":"+(prepared?.sha256??"file")} slug={slug} entry={e.id} busy={busy}
      prepared={prepared} clipMinimum={clipMinimum} onOccupied={setOccupied} onClearPrepared={()=>setPrepared(undefined)}
      bind={(runId,digest)=>send(path+"/bind-run","POST",{run_id:runId,confirmed_source_sha256:digest})}/>}
    {!localTemplate && e.stage==="PLANNED"&&!e.preview_sha256 && <Button size="sm" disabled={busy||["QUEUED","LEASED","RUNNING"].includes(e.job_state??"")}
      onClick={()=>send(path+"/render","POST",retryPreview?{previous_job_id:e.job_id}:{})}>
      {retryPreview?t("Повторить подготовку тестового видео","Retry mock preview"):t("Подготовить тестовое видео","Render mock preview")}</Button>}
    {e.job_state && <small>{t("Задание","Job")} · {e.job_state}</small>}
    {e.preview_sha256 && <details><summary>{t("Предпросмотр тестового видео","View mock video")}</summary>
      <video controls preload="none" width="320" src={dailyPath(slug)+path+"/preview.mp4"} aria-label={t("Локальное тестовое видео","Local mock preview")}/>
      <p><a download href={dailyPath(slug)+path+"/preview.mp4"}>{t("Сохранить тестовый MP4","Download mock MP4")}</a> ·
        {" "}<Link to={accountPath(slug)}>{t("Импорт в S1","Import into S1")}</Link></p></details>}
    {!localTemplate && !e.run_id && <div className="stack-sm"><Field htmlFor={"run-"+e.id} label={t("Прогон этого аккаунта","Run in this account")}>
      <select id={"run-"+e.id} className="input" value={source?choice:""} onChange={ev=>{setChoice(ev.target.value);setConfirmed(false);}}>
        <option value="">{t("Выберите источник","Choose a source")}</option>
        {candidates.map(r=><option key={r.id} value={r.id+"@"+(r.source_sha256??e.preview_sha256)}>{r.title || r.id} · {r.id}</option>)}</select></Field>
      {source&&!exact && <label><input type="checkbox" checked={confirmed} onChange={ev=>setConfirmed(ev.target.checked)}/>
        {" "}{t("Подтверждаю другой исходник","I confirm this separate source")} <code>{source.source_sha256}</code></label>}
      <Button size="sm" disabled={busy||!source||(!exact && (!confirmed||!source.source_sha256))} onClick={()=>source && send(path+"/bind-run","POST",
        {run_id:source.id,...(exact?{}:{confirmed_source_sha256:source.source_sha256})})}>{t("Привязать прогон","Bind run")}</Button></div>}
    {run && run.state !== "COMPLETED" && <details><summary>{t("Результат прогона S1","S1 run result")}</summary>
      <p><code>{run.id}</code> · {run.state}{run.outcome_code && <> · <code>{run.outcome_code}</code></>}</p>
      {noCandidates && <p>{t("S1 не нашёл фрагментов, которые соответствуют правилам отбора.",
        "S1 found no clips that meet the selection rules.")} {run.clip_min_ms != null &&
        t(`Для этого прогона минимальная длительность фрагмента — ${run.clip_min_ms/1000} с.`,
          `This run required clips of at least ${run.clip_min_ms/1000} s.`)}</p>}
      {failed && run.outcome_code === "NO_SPEECH_DETECTED" && <p>{t("S1 не распознал речь в исходнике.","S1 detected no speech in the source.")}</p>}
      {(noCandidates || (failed && run.outcome_code === "NO_SPEECH_DETECTED")) && <p>{t(
        "Готовый монтаж можно сохранить в разделе «Собрать ролик из референсов». Для нарезки используйте более длинный исходник с речью.",
        "You can download a completed edit from “Edit a video from references”. For clipping, choose a longer source with speech.")}</p>}
    </details>}
    {canOpenReview && e.run_id && <Link to={accountPath(slug,"review")+"?run="+encodeURIComponent(e.run_id)}>{t("Открыть этот прогон в Review","Open this run in Review")}</Link>}
    {!e.brief?.monetization && canOpenReview && !inRun.length && <p>{t("Текущего одобренного мастера нет. Проверьте этот прогон в Review.",
      "There is no current approved master. Check this run in Review.")}</p>}
    {!e.brief?.monetization && e.run_id && masterChoices.length>0 && <><Field htmlFor={"master-"+e.id} label={t("Одобренный мастер этого прогона","Approved master for this run")}>
      <select className="input" id={"master-"+e.id} value={master?selected:""} onChange={ev=>setSelected(ev.target.value)}>
        <option value="">{t("Выберите мастер","Choose a master")}</option>
        {masterChoices.map(m=><option key={m.artifact_id} value={selection(m)}>{m.label} · {m.sha256.slice(0,12)}</option>)}</select></Field>
      {master && <code>{master.sha256}</code>}
      <Button disabled={!master||busy} onClick={()=>{
        if(!master)return;
        bind({entry:e,selected:binding(master)});
        setSelected("");
      }}>{e.master?t("Заменить закреплённый мастер","Replace pinned master"):t("Привязать одобренный мастер","Bind approved master")}</Button></>}
    {e.master && <p>{t("Закреплённый мастер","Pinned master")} · <code>{e.master.sha256}</code></p>}
    {failedPin && !master && (confirmsSelection(e,failedPin)
      ? <p role="status">{t("Выбранный мастер закреплён.","Selected master pinned.")}</p>
      : <p role="alert">{e.master
        ? t("Сохранённые данные отличаются от выбранных. Проверьте версию мастера, решение Review и права.",
          "The saved details differ from your selection. Check the master version, Review decision and rights.")
        : t("Привязка не подтверждена. Проверьте задание перед повторной попыткой.",
          "Binding was not confirmed. Check the assignment before trying again.")}</p>)}
  </div>;
}

export function DailyBatch(){
  const t=useLocalCopy(), {accounts}=useCurrentAccount(), cache=useQueryClient();
  const active=accounts.filter(a=>a.status==="ACTIVE");
  const qs=useQueries({queries:active.map(a=>({queryKey:["social-daily",a.slug],retry:false,
    queryFn:({signal}:{signal:AbortSignal})=>api<Daily>(dailyPath(a.slug),"GET",undefined,{signal})}))});
  const [day,setDay]=useState(""),[selected,setSelected]=useState<Record<string,number>>({}),[message,setMessage]=useState("");
  const mutation=useMutation({retry:false,mutationFn:(rows:{slug:string;expected_version:number}[])=>
    api("/api/social/daily/prepare","POST",{day,accounts:rows}),onSuccess:async()=>{
      setSelected({});setMessage(t("Ежедневные задания подготовлены.","Daily assignments prepared."));await cache.invalidateQueries({queryKey:["social-daily"]});},
    onError:()=>setMessage(t("Проверьте дату и версии выбранных профилей.","Check the date and selected profile versions."))});
  const rows=Object.entries(selected).map(([slug,expected_version])=>({slug,expected_version}));
  const stale=rows.some(r=>qs[active.findIndex(a=>a.slug===r.slug)]?.data?.profile?.version!==r.expected_version);
  const busy=useRef(false);
  return <Card title={t("Ежедневные задания по аккаунтам","Daily assignments by account")}><form className="stack" onSubmit={async e=>{
    e.preventDefault();if(busy.current||!day||!rows.length||stale)return;busy.current=true;
    try {await mutation.mutateAsync(rows);} catch {/* Error is shown by onError. */}finally{busy.current=false;}
  }}><Field htmlFor="daily-batch-date" label={t("Локальная дата каждого аккаунта","Local day in each account")}>
    <input className="input" id="daily-batch-date" type="date" required value={day} onChange={e=>{setDay(e.target.value);setMessage("");}}/></Field>
    {active.map((a,i)=>{const profile=qs[i]?.data?.profile;return <label key={a.id}><input type="checkbox"
      disabled={mutation.isPending||(!selected[a.slug]&&(!profile?.enabled||qs[i]?.isError))} checked={!!selected[a.slug]} onChange={e=>{
        const next={...selected};if(e.target.checked&&profile)next[a.slug]=profile.version;else delete next[a.slug];
        setSelected(next);setMessage("");
      }}/> {a.name} · {profile?.enabled ? profile.local_time+" "+profile.timezone : qs[i]?.isPending?t("Загрузка…","Loading…"):t("Нет доступного профиля","Profile unavailable")}</label>})}
    {stale && <p role="alert">{t("Один из профилей изменился. Выберите его снова.","A profile changed. Select that account again.")}</p>}
    <div><Button type="submit" disabled={!day||stale||!rows.length||rows.length>50||mutation.isPending}>{t("Подготовить задания","Prepare assignments")} · {rows.length}</Button></div>
    <div role="status">{message}</div></form></Card>;
}
