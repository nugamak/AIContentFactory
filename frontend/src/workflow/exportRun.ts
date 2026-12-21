import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { JobState } from "../api/types";

export interface Tool {
  tool_id:string; connection_id:string; display_name:string; capability_sha256:string;
  readiness:string; external_calls:boolean; cost?:{currency:string;unit:string;external_cost_micros:number|null};
}
export interface EditPin {
  graph?:{data:import("./graph").Graph & {flow_id:string;revision:number};audio_intent:"AUDIBLE"|"INTENTIONAL_SILENCE"};
  version:number; sha256:string; source_job_id:string; source_sha256:string;
  connection_id:string; capability_sha256:string; audio_kbps:number;
}
export interface Execution {
  graph_run?:{job_id:string;state:JobState;phase:"ASSEMBLY"|"MASTER"|"READY";master:string|null;attempts:number};
  schema:string; account_id:string; account_slug:string; workflow_id:string;
  version:number; sha256:string; node_id:string; connection_id:string;
  source_job_id:string; source_sha256:string; run_id:string|null; attempts:number;
  state:JobState|"NOT_STARTED"; error_code:string|null;
  output:{sha256:string;size_bytes:number}|null;
  review:{run_id:string;item_id:string;edit_version_id:string}|null;
}

export const allowed=(item:Tool)=>item.readiness==="READY" && item.external_calls===false &&
    item.cost?.currency==="USD" && item.cost.unit==="run" && item.cost.external_cost_micros===0;

export function useExportTools(slug:string) {
  return useQuery({queryKey:["edit-tools",slug],retry:false,staleTime:0,refetchOnMount:"always",
    queryFn:({signal})=>api<{schema:string;tools:Tool[]}>("/api/accounts/"+encodeURIComponent(slug)+"/connections/tools","GET",undefined,{signal})});
}

export function useExportVersions(path:string) {
  return useQuery({queryKey:["edit-revisions",path],retry:false,staleTime:0,refetchOnMount:"always",
    queryFn:({signal})=>api<{versions:EditPin[];sources?:{job_id:string;sha256:string;audio:string}[]}>(path,"GET",undefined,{signal})});
}

export function useExportTrace(path:string, pin:EditPin) {
  const query=new URLSearchParams({version:String(pin.version),sha256:pin.sha256});
  return useQuery({
    queryKey:["daily-export-trace",path,pin.version,pin.sha256],retry:false,gcTime:0,staleTime:0,
    queryFn:({signal})=>api<Execution>(path+"/run?"+query,"GET",undefined,{signal}),
    refetchInterval:q=>q.state.data?.run_id && !q.state.error &&
      [q.state.data.state,q.state.data.graph_run?.state].some(state=>
        state && ["QUEUED","LEASED","RUNNING","WAITING_RESOURCE","RETRY_SCHEDULED"].includes(state)) ? 5000 : false,
  });
}

export function matchesTrace(result:Execution, path:string, slug:string, pin:EditPin) {
  return result.schema==="factory.run/1" && result.node_id==="daily.finalize"
    && result.account_slug===slug && path.endsWith("/entries/"+encodeURIComponent(result.workflow_id)+"/assembly/workflow")
    && result.sha256===pin.sha256 && result.version===pin.version && result.connection_id===pin.connection_id
    && result.source_job_id===pin.source_job_id && result.source_sha256===pin.source_sha256;
}

export function runExport(path:string, pin:EditPin, reviewConfirmed=false) {
  if(pin.graph && !reviewConfirmed)throw new Error("CUT_GRAPH_RIGHTS_REQUIRED");
  return api<{job_id:string;review_job_id?:string}>(path+"/run","POST",{
    ...(pin.graph ? {review:{rights_confirmed:true,audio_intent:pin.graph.audio_intent}} : {}),
    confirmed:true, max_external_cost_usd_micros:0, version:pin.version, sha256:pin.sha256,
  });
}

export function sendWhole(assembly:string, job:string, receipt:{sha256:string;audio:string}) {
  return api<NonNullable<Execution["review"]>>(assembly+"/review","POST",{
    job_id:job, sha256:receipt.sha256, rights_confirmed:true,
    audio_intent:receipt.audio==="silent_aac" ? "INTENTIONAL_SILENCE" : "AUDIBLE",
  });
}
