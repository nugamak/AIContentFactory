import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import type { Message, Plan, Shot } from "./types";

type Lines = Pick<Shot, "scene" | "action" | "dialogue">;
type Suggestion = { entry: string; packet: string; model: string; shots: Lines[] };
interface Props {
  slug: string; planId: string; version: number; sha: string; plan: Plan; t: Message;
  job?: {entry:string; id:string};
  apply: (shots: Lines[]) => void;
}
const digest = /^[0-9a-f]{64}$/;
const entryId = /^[0-9A-HJKMNP-TV-Z]{26}$/;
const object = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);
const text = (v: unknown, max: number): v is string => typeof v === "string" && v.trim().length > 0 && v.length <= max;

function readSuggestion(data: unknown, props: Props): Suggestion | null {
  if (!object(data) || data.schema !== "factory.local-script.v1" || data.account_slug !== props.slug ||
      data.plan_id !== props.planId || data.plan_version !== props.version || data.plan_sha256 !== props.sha ||
      data.character_id !== props.plan.character.id || data.character_version !== props.plan.character.version ||
      data.language !== "ru" || props.plan.language !== "ru" || !text(data.entry_id, 26) || !entryId.test(data.entry_id) ||
      !text(data.packet_sha256, 64) || !digest.test(data.packet_sha256) || !object(data.provenance) ||
      !text(data.provenance.model, 200) || !text(data.provenance.model_sha256, 64) || !digest.test(data.provenance.model_sha256) ||
      !Array.isArray(data.shots) || data.shots.length !== 3 || props.plan.shots.length !== 3 ||
      props.plan.shots.some(s => s.duration !== 5)) return null;
  const shots: Lines[] = [];
  for (const shot of data.shots) {
    if (!object(shot) || !text(shot.scene, 100) || !text(shot.action, 100) || !text(shot.dialogue, 1000)) return null;
    shots.push({scene:shot.scene, action:shot.action, dialogue:shot.dialogue});
  }
  return {entry:data.entry_id,packet:data.packet_sha256,model:data.provenance.model,shots};
}

export function LocalScript(props: Props) {
  const {slug,t,apply} = props;
  const [proposal,setProposal] = useState<Suggestion | null>(null);
  const [error,setError] = useState("");
  const [loading,setLoading] = useState(false);
  const current = useRef<AbortController | null>(null);
  useEffect(()=>()=>current.current?.abort(),[]);
  async function open(source: File | "job") {
    current.current?.abort();
    const control = new AbortController();
    current.current = control;
    setProposal(null); setError(""); setLoading(true);
    try {
      let data:unknown;
      if(source==="job"){
        const job=props.job;
        if(!job || !entryId.test(job.entry) || !entryId.test(job.id)) throw Error();
        const path="/api/accounts/"+encodeURIComponent(slug)+"/social/daily/entries/"+job.entry+"/script-proposal?job_id="+job.id;
        const state=await api<{state:string;job_id:string;proposal:unknown}>(path,"GET",undefined,{signal:control.signal});
        if(state.state!=="COMPLETED"||state.job_id!==job.id||!object(state.proposal)||state.proposal.entry_id!==job.entry)throw Error();
        data=state.proposal;
      } else {
        if (source.size > 64*1024) throw Error();
        data=JSON.parse(await source.text());
      }
      const suggestion = readSuggestion(data, props);
      if (!suggestion || !object(data) || control.signal.aborted) throw Error();
      const path = "/api/accounts/"+encodeURIComponent(slug)+"/social/daily/entries/"+suggestion.entry+"/script-proposal/validate";
      const checked = await api<{packet_sha256:string;proposal_sha256:string}>(path,"POST",data,{signal:control.signal});
      if(checked.proposal_sha256!==data.proposal_sha256 || checked.packet_sha256!==suggestion.packet)throw Error();
      if (!control.signal.aborted) setProposal(suggestion);
    } catch (cause) {
      if (!control.signal.aborted) {
        const code=cause instanceof ApiError?cause.code:null;
        const message=code==="SCRIPT_REPEATS_STORYBOARD"
          ?t("Сценарий повторяет исходник. Выберите предложение с новыми действиями и репликами.",
              "The script repeats the source. Choose a proposal with new actions and dialogue.")
          :code==="SCRIPT_RESPONSE_TEXT" || code==="SCRIPT_DIALOGUE_TOO_LONG"
          ?t("Проверьте текст сцен. Для этого профиля нужны короткие реплики на русском языке.",
              "Check the scene text. This profile requires short dialogue in Russian.")
          :t("Файл не соответствует доступному заданию и выбранной версии раскадровки.",
              "This file does not match an accessible assignment and the selected storyboard version.");
        setError(message);
      }
    } finally { if (!control.signal.aborted) setLoading(false); }
  }
  return <details open={props.job?true:undefined}><summary>{t("Импорт локального сценария", "Import local script")}</summary>
    {props.job && <button type="button" disabled={loading} onClick={()=>void open("job")}>{t("Прочитать результат задания","Read the job result")}</button>}
    <label>{t("Локальное предложение (JSON)", "Local suggestion (JSON)")}
      <input type="file" accept=".json,application/json" onChange={e=>{const file=e.currentTarget.files?.[0];if(file)void open(file);}}/></label>
    {loading && <p role="status">{t("Проверяем задание…","Checking the assignment…")}</p>}
    {error && <p role="alert">{error}</p>}
    {proposal && <div><p>{t("Модель, указанная в предложении","Model declared in the proposal")} · {proposal.model}</p><ol>{proposal.shots.map((shot,i)=><li key={i}>
      <strong>{shot.scene}</strong> · {shot.action}<p>{shot.dialogue}</p></li>)}</ol>
      <button type="button" onClick={()=>apply(proposal.shots)}>{t("Применить три сцены к черновику","Apply three scenes to the draft")}</button></div>}
  </details>;
}
