import { useMutation } from "@tanstack/react-query";
import { api } from "../api/client";
import type { Compiled, Message, Plan, Revision, ShotDirection } from "./types";

type Props = {
  root:string; id:string; version:number; position:number; plan:Plan; frozen:Compiled;
  apply:(direction:ShotDirection)=>void; t:Message;
};

// Only offer to remove cues the compiler explicitly ignored. Never infer a new
// camera, force an axis change or override custom lighting from a warning.
function propose(current:ShotDirection, warnings:string[], t:Message) {
  const next={...current};
  const changes:{label:string; before:string; after:string; warning:string}[]=[];
  const inherit=t("Как в предыдущем кадре","Inherit from the previous shot");
  const side=(s:string)=>({left:t("слева","left"),right:t("справа","right"),
    front:t("спереди","front"),back:t("сзади","back")} as Record<string,string>)[s]??s;
  for (const warning of warnings) {
    if (warning==="DIRECTOR_AXIS_CONFLICT" && current.axis) {
      next.axis=null;
      changes.push({warning,label:t("Ось","Axis"),before:side(current.axis),after:inherit});
    }
    if (warning==="DIRECTOR_LIGHT_CONFLICT" && (current.light_source||current.light_side)) {
      next.light_source=null;
      next.light_side=null;
      changes.push({warning,label:t("Свет","Lighting"),
        before:[current.light_source,current.light_side && side(current.light_side)].filter(Boolean).join(" · "),after:inherit});
    }
    if (warning==="DIRECTOR_WORLD_CONFLICT" && current.world_anchor) {
      next.world_anchor=null;
      changes.push({warning,label:t("Ориентир","Landmark"),before:current.world_anchor,after:inherit});
    }
    if (warning==="DIRECTOR_CAMERA_CUE_CONFLICT" && current.move_cue) {
      next.move_cue=null;
      changes.push({warning,label:t("Движение камеры","Camera trigger"),before:current.move_cue,after:t("Убрать условие","Remove trigger")});
    }
    if (warning==="DIRECTOR_EDIT_HOLD_TOO_SHORT" && current.hold_after_line) {
      next.hold_after_line=false;
      changes.push({warning,label:t("После реплики","After the line"),before:t("Пауза","Hold"),after:t("Без паузы","No hold")});
    }
  }
  return {next,changes};
}

export function DirectorRepair({root,id,version,position,plan,frozen,apply,t}:Props) {
  const shot=plan.shots[position]!;
  const rows=frozen.document.shots;
  const {next,changes}=propose(shot.director??{},rows[position]!.warnings,t);
  const check=useMutation({retry:false,mutationFn:async()=>{
    const draft={...plan,shots:plan.shots.map((s,i)=>i===position?{...s,director:next}:s)};
    // The existing preview checks account ownership and consent, then compiles
    // all dependent shots. Reject drift even in a later shot.
    const preview=await api<Compiled>(root+"/preview","POST",draft);
    const checked=preview.document.shots;
    if (checked.length!==rows.length || checked.some((s,i)=>{
      const previous=rows[i]!;
      const expected=previous.warnings.filter(w=>i!==position || !changes.some(c=>c.warning===w));
      return s.prompt!==previous.prompt || s.number!==previous.number ||
        s.start_s!==previous.start_s || s.end_s!==previous.end_s ||
        JSON.stringify(s.warnings)!==JSON.stringify(expected);
    })) return false;
    const latest=await api<Revision<Compiled>>(root+"/documents/plan/"+id);
    return latest.id===id && latest.version===version && latest.payload.sha256===frozen.sha256;
  }});
  if (!changes.length) return null;
  return <details>
    <summary>{t("Согласовать указания кадра","Reconcile shot cues")} {position+1}</summary>
    <p>{t("Локальная проверка правил","Local rule check")} · v{version} · {frozen.sha256.slice(0,12)} · 0 USD</p>
    <ul>{changes.map(c=><li key={c.warning}><strong>{c.label}</strong> · {c.before} → {c.after}</li>)}</ul>
    <p>{t("В черновике уберём только пропущенные указания. Проверим промпты всех кадров. Рендер не запускается.",
          "Remove ignored cues in this draft only. Check every shot prompt. No render will start.")}</p>
    <button type="button" disabled={check.isPending} onClick={()=>check.mutate(undefined,{
      onSuccess:valid=>{if(valid)apply(next);},
    })}>{t("Проверить и исправить черновик","Check and fix draft")}</button>
    {(check.isError||check.data===false) && <p role="alert">{t(
      "Исправление не применено. Откройте свежую версию и проверьте права и указания.",
      "No change applied. Open the latest version and check permissions and cues.")}</p>}
  </details>;
}
