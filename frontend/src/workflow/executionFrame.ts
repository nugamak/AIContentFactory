import type { Execution, EditPin } from "./exportRun";
import type { Text } from "./graph";

export type Phase = "unknown"|"idle"|"waiting"|"leased"|"running"|"done"|"error"|"paused"|"cancelled"|"skipped"|"reused";
export type Preview = { url: string; video: boolean; audio?: boolean; poster?: string; origin?: "previous"|"final"|"intermediate"|"reference"; version?: number };
export type Stage = { phase: Phase; detail?: string; href?: string; media?: Preview };
export type Signal = { phase: Phase; bound?: boolean };
export type Frame = {
  identity: string; updated: number; stale: boolean; stages: Record<string, Stage>; wires: Record<string, Signal>;
  attempts: [number,number];
};
export const wireKey=(source:string,target:string)=>JSON.stringify([source,target]);

function phase(state: string): Phase {
  switch(state) {
    case "NOT_STARTED": return "idle";
    case "LEASED": return "leased";
    case "RUNNING": return "running";
    case "COMPLETED": return "done";
    case "FAILED": case "DEAD_LETTER": return "error";
    case "CANCELLED": return "cancelled";
    case "QUEUED": case "WAITING_RESOURCE": case "WAITING_APPROVAL":
    case "WAITING_QUOTA": case "RETRY_SCHEDULED": return "waiting";
    default: return "unknown";
  }
}

// Only the closed server-validated §M lane has this mapping. Never match an editor
// draft to a job by title, stage name, account age or the latest queue page.
export function exportFrame(pin:EditPin, run:Execution, updated:number, t:Text,
  states:Record<string,string>, media?:Preview):Frame | undefined {
  const g=pin.graph?.data;
  if (!g?.flow_id || !Array.isArray(g.nodes) || !Array.isArray(g.edges) || !Number.isSafeInteger(g.revision) || g.revision<1 || g.nodes?.length!==3 ||
      g.edges?.length!==2 || !Array.isArray(g.group) || g.edges.some(e=>!e?.source || !e.target) || g.nodes.some(n=>!n?.id || !Number.isFinite(n.position?.x) || !Number.isFinite(n.position?.y)) ||
      new Set(g.nodes.map(n=>n.id)).size!==3 || pin.sha256!==run.sha256 || pin.version!==run.version) return;
  const src=g.nodes.find(n=>n.kind==="assembly"), edit=g.nodes.find(n=>n.kind==="finalize"), review=g.nodes.find(n=>n.kind==="review");
  if (!src || !edit || !review || !g.edges.some(e=>e.source===src.id && e.target===edit.id) ||
      !g.edges.some(e=>e.source===edit.id && e.target===review.id)) return;
  const next=run.graph_run;
  const queue=(job:string)=>"/queue?"+new URLSearchParams({account:run.account_slug,job});
  const waiting=run.state==="NOT_STARTED";
  const bound=!!(run.output && run.state==="COMPLETED" && run.review && (next?.phase==="MASTER" || next?.phase==="READY"));
  const finish=phase(run.state);
  const handoff=waiting?"idle":phase(next?.state??"");
  const audio="AAC "+pin.audio_kbps+" kb/s";
  const reviewDetail=next?.phase==="MASTER" ? t("Подготовка мастера","Preparing master") :
    next?.phase==="READY" ? t("Проверка мастера","Master verification") : t("Исходная сборка","Source edit");
  const stages: Record<string, Stage>={
    [src.id]:{phase:"reused",detail:t("Исходная сборка","Source edit")+" · "+pin.source_sha256.slice(0,8),href:queue(pin.source_job_id)},
    [edit.id]:{phase:finish,detail:run.error_code || (finish==="waiting"?states[run.state]:audio),
      href:run.run_id?queue(run.run_id):undefined},
    [review.id]:{phase:handoff,detail:next && handoff==="waiting" ? states[next.state] : reviewDetail,
      href:next?queue(next.job_id):undefined,media:bound && handoff==="done" ? media:undefined}
  };
  return {
    identity:JSON.stringify([run.account_id,g.flow_id,g.revision,pin.version,pin.sha256,run.run_id,next?.job_id]),
    updated,stale:false,stages,attempts:[run.attempts,next?.attempts??0],
    wires:{
      [wireKey(src.id,edit.id)]:{phase:finish},
      [wireKey(edit.id,review.id)]:{phase:bound || handoff!=="running" ? handoff : "waiting",bound}
    }
  };
}

// A pulse belongs to a newly observed binding in one continuous attempt.
export function transfers(previous:Frame|undefined, current:Frame):string[] {
  if(!previous || previous.identity!==current.identity || previous.stale || current.stale ||
     current.updated<=previous.updated || current.updated-previous.updated>15000 ||
     current.attempts.some((v,i)=>previous.attempts[i]!==v)) return [];
  return Object.keys(current.wires).filter(id=>current.wires[id]?.bound &&
    previous.wires[id]?.bound===false && ["done","running"].includes(current.wires[id]!.phase));
}

export function accepts(previous:Frame|undefined,next:Frame) {
  return !previous || previous.identity!==next.identity ||
    (next.updated>=previous.updated && next.attempts.every((v,i)=>v>=previous.attempts[i]!));
}
