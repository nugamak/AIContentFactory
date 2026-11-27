import { useId, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { Button, Field } from "../components/primitives";
import { useI18n } from "../i18n";
import { socialPath } from "./socialTypes";
import type { Attempt, Provider, Submit, Target, Template } from "./socialTypes";

export function useLocalCopy() {
  const {lang} = useI18n();
  return (ru: string, en: string) => lang === "ru" ? ru : en;
}

type GrantReport = {state:string;missing_scopes:string[];live_verified:false;revision:number};
export function GrantDiagnostics({slug,id,version}:{slug:string;id:string;version:number}) {
  const t=useLocalCopy();
  const report=useQuery({queryKey:["social-credential-check",slug,id,version],enabled:false,retry:false,
    queryFn:({signal})=>api<GrantReport>(socialPath(slug)+"/connections/"+encodeURIComponent(id)+"/diagnosis","GET",undefined,{signal})});
  const labels:Record<string,string>={
    CREDENTIAL_MISSING:t("Сохранённый доступ отсутствует.","No cached credential."),
    STORE_UNAVAILABLE:t("Хранилище учётных данных недоступно.","The credential store is unavailable."),
    CACHED_UNVERIFIED:t("Данные найдены в хранилище. Площадка не проверялась.","Credentials found locally. Platform access remains unverified."),
    EXPIRED:t("Срок сохранённого доступа истёк.","The cached credential has expired."),
    MISSING_SCOPES:t("У сохранённого доступа недостаточно разрешений.","The cached grant lacks required permissions."),
    REVOKED:t("Доступ отозван.","The grant was revoked."), INVALID_RECORD:t("Сохранённая запись недействительна.","The cached record is invalid."),
    BINDING_CHANGED:t("Привязка изменилась. Обновите список.","The binding changed. Refresh the list.")
  };
  const r=report.data;
  const valid=r && r.live_verified===false && r.revision===version && Object.hasOwn(labels,r.state);
  return <div><Button size="sm" disabled={report.isFetching} onClick={()=>void report.refetch()}>
    {t("Проверить локальный доступ","Check cached access")}</Button>
    <div role="status" aria-live="polite">{report.isFetching?t("Проверка…","Checking…"):report.isError?
      t("Диагностика недоступна.","Diagnostics unavailable."):r?valid?labels[r.state]:t("Нет подтверждённых данных.","No verified information."):""}</div>
    {valid && r.state==="MISSING_SCOPES" && <small>{r.missing_scopes.join(", ")}</small>}</div>;
}

const optionNames: Record<string, [string,string]> = {
  reply_settings: ["Кто может ответить","Who can reply"], privacyStatus: ["Видимость","Visibility"],
  share_to_feed: ["Показывать в ленте","Share to feed"], is_made_with_ai: ["Отметка об использовании ИИ","AI disclosure"],
  privacy_level: ["Видимость","Visibility"], lang: ["Язык публикации","Post language"],
  following: ["Подписки","People you follow"], mentionedUsers:["Упомянутые пользователи","Mentioned users"],
  private:["Приватно","Private"], SELF_ONLY:["Только я","Only me"], PUBLIC_TO_EVERYONE:["Все","Everyone"], true:["Да","Yes"], false:["Нет","No"],
  ru:["Русский","Russian"], en:["Английский","English"],
};

export function SettingFields({provider, values, onChange}: {provider: Provider | undefined; values:Record<string,string>;
  onChange:(v:Record<string,string>)=>void}) {
  const id = useId(), t = useLocalCopy();
  const label = (s:string) => optionNames[s] ? t(...optionNames[s]!) : s;
  return <>{Object.entries(provider?.policy?.mock.settings ?? {}).map(([name,options]) =>
    <Field key={name} htmlFor={id+name} label={label(name)}><select className="input" id={id+name}
      value={values[name] ?? ""} onChange={e => {
        const next = {...values}; if(e.target.value) next[name]=e.target.value; else delete next[name]; onChange(next);
      }}><option value="">{t("По умолчанию в имитаторе","Simulator default")}</option>
      {options.map(v=><option key={v} value={v}>{label(v)}</option>)}</select></Field>)}</>;
}

export function TemplateActions({templates,provider,target,submit,onApply,busy}: {templates:Template[];
  provider:Provider; target:Pick<Target,"text"|"settings">; submit?:Submit; onApply:(row:Template)=>void; busy:boolean}) {
  const id=useId(), t=useLocalCopy();
  const [chosen, setChosen] = useState<Template|null>(null), [name,setName]=useState("");
  const choices=templates.filter(row=>row.platform===provider.platform);
  const current=choices.find(row=>row.id===chosen?.id && row.version===chosen.version);
  const stale=!!chosen && !current;
  return <details className="social-options"><summary>{t("Шаблоны текста и параметров","Text and settings templates")}</summary>
    <div className="stack-sm"><Field htmlFor={id} label={t("Шаблон этого аккаунта","Account template")}>
      <select className="input" id={id} value={current?.id ?? ""} onChange={e=>{
        const row=choices.find(v=>v.id===e.target.value) ?? null; setChosen(row); setName(row?.name ?? "");
      }}><option value="">{t("Новый шаблон","New template")}</option>{choices.map(row=>
        <option key={row.id} value={row.id}>{row.name} · v{row.version}</option>)}</select></Field>
    {stale && <p role="status">{t("Версия шаблона изменилась. Выберите его снова.","The template changed. Select its current version.")}</p>}
    {current && <Button size="sm" type="button" disabled={busy} onClick={()=>onApply(current)}>
      {t("Подставить текст и параметры","Apply text and settings")}</Button>}
    {submit && <>
      <Field label={t("Название шаблона","Template name")} htmlFor={id+"name"}><input id={id+"name"}
        maxLength={80} className="input" value={name} onChange={e=>setName(e.target.value)} /></Field>
      <div className="btn-row"><Button type="button" size="sm" disabled={busy || stale || !name.trim() || !target.text.trim()}
        onClick={()=>submit({method:"PUT",path:"/templates",body:{name:name.trim(),platform:provider.platform,
          text:target.text,settings:target.settings ?? {},...(current?{id:current.id,expected_version:current.version}:{})},
          notice:t("Шаблон сохранён.","Template saved.")})}>{t("Сохранить шаблон","Save template")}</Button>
        {current && <Button type="button" size="sm" disabled={busy} onClick={()=>submit({method:"POST",
          path:"/templates/"+encodeURIComponent(current.id)+"/archive",body:{expected_version:current.version},
          notice:t("Шаблон убран в архив.","Template archived.")})}>{t("В архив","Archive template")}</Button>}
      </div></>}
    </div></details>;
}

export function Reschedule({job,zone,submit,busy}:{job:Attempt;zone:string;submit:Submit;busy:boolean}) {
  const t=useLocalCopy(), id=useId(), [when,setWhen]=useState("");
  const last=useRef<{body:string;id:string}|null>(null);
  if(job.state!=="QUEUED" || !job.manifest_sha256 || Date.parse(job.scheduled_at)<=Date.now()) return null;
  return <details className="social-options"><summary>{t("Перенести на другое время","Reschedule")}</summary>
    <form className="social-controls" onSubmit={e=>{e.preventDefault();if(busy||!when) return;
      const body={expected_manifest_sha256:job.manifest_sha256,local_time:when,timezone:zone};
      const key=JSON.stringify(body);
      if(last.current?.body!==key) last.current={body:key,id:crypto.randomUUID()};
      submit({method:"POST",path:"/jobs/"+encodeURIComponent(job.id)+"/reschedule",
        body:{...body,request_id:last.current.id},notice:t("В расписании создана замена.","Replacement added to the calendar.")});
    }}>
      <Field htmlFor={id} label={t("Новое время","New time")+" · "+zone}><input className="input" id={id} type="datetime-local"
        required value={when} onChange={e=>setWhen(e.target.value)} /></Field>
      <Button size="sm" disabled={busy||!when} type="submit">{t("Подтвердить перенос","Confirm new time")}</Button>
    </form></details>;
}

export function VerifiedPostLink({row}:{row:{platform:string;mode:string;provenance:string;state:string;post_id:string|null;post_url?:string|null}}) {
  const t=useLocalCopy();
  if(row.platform!=="YOUTUBE" || row.state!=="UPLOAD_ACCEPTED" || row.mode!=="OPERATOR" || row.provenance!=="OAUTH" ||
     !row.post_id || !/^[A-Za-z0-9_-]{11}$/.test(row.post_id) || !row.post_url) return null;
  const canonical="https://www.youtube.com/watch?v="+row.post_id;
  if(row.post_url!==canonical && row.post_url!=="https://youtu.be/"+row.post_id) return null;
  return <a href={canonical} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">{t("Открыть на YouTube","Open on YouTube")}</a>;
}
