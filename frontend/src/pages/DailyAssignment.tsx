import { useRef, useState } from "react";
import { ArrowRight } from "lucide-react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "../api/client";
import { type Compiled, type Revision } from "../creative/types";
import { accountPath } from "../layout/AccountContext";
import { useLocalCopy } from "./socialTools";
import { socialPath } from "./socialTypes";
import { ErrorState } from "../components/states";
import { DailyScriptProposal } from "./DailyScriptProposal";

type Saved = Revision<Compiled>;
const libraryPath=(slug:string)=>"/api/accounts/"+encodeURIComponent(slug)+"/creative-library";

export function Assignment({slug,project}:{slug:string;project:{id:string;version:number;digest?:string}}) {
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
  if (id!==project.id || version!==project.version || (project.digest && payload.sha256!==project.digest)) {
    return <p role="alert">{t("Версия изменилась. Откройте сохранённую раскадровку заново.","Revision mismatch. Reopen the saved storyboard.")}</p>;
  }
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
