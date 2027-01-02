import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { Clapperboard } from "lucide-react";
import { Link, useLocation, useNavigate, useNavigationType } from "react-router-dom";
import { api } from "../api/client";
import { Button, ButtonLink } from "../components/primitives";
import { accountPath } from "../layout/AccountContext";
import { useLocalCopy } from "../pages/socialTools";
import { exportOrigin } from "../review/ExportOrigin";
import type { RenderStatus } from "../review/types";
import type { Execution } from "./exportRun";

export type Verified={artifact:string;item:string;edit:string;url:string};
export type ReportMaster=(media:Verified|undefined)=>void;
type Review=NonNullable<Execution["review"]>;

// Studio → Queue → Review has two Back steps. Keep only the most recent
// departure for each page, scoped to the history entry and exact target.
const departures = new Map<string, { key: string; to: string }>();
export function useRememberResult() {
  const { key, pathname } = useLocation();
  const page = pathname === "/queue" ? "queue" : "studio";
  const remember = (e: React.MouseEvent<HTMLAnchorElement>, to: string) => {
    if (!e.defaultPrevented && e.button === 0 && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey)
      departures.set(page, { key, to });
  };
  return { key, page, remember };
}

// Each check can replace its button with a loading message, another retry
// or the confirmed link. Restore keyboard focus only if the user left it here.
type RetryFocus = React.RefObject<boolean>;
function restoreRetry(target: HTMLElement | null, retry?: RetryFocus) {
  if (!target || !retry?.current) return;
  retry.current = false;
  if (document.activeElement === document.body) target.focus();
}

export function CheckAgain({busy, retry, check}: {busy:boolean; retry:RetryFocus; check:()=>Promise<unknown>}) {
  const t = useLocalCopy();
  return <Button size="sm" ref={button=>{if (!busy) restoreRetry(button,retry);}}
    aria-disabled={busy} aria-busy={busy}
    onKeyDown={e=>{if(e.key==="Enter" && e.repeat)e.preventDefault();}}
    onClick={e=>{
      if (busy) return;
      retry.current = document.activeElement === e.currentTarget;
      void check();
    }}>
    {t("Проверить ещё раз","Check again")}</Button>;
}

export function ResultLink({retry,inline,...props}: React.ComponentProps<typeof ButtonLink> & {retry?:RetryFocus;inline?:boolean}) {
  const { key, page, remember } = useRememberResult();
  const back = useNavigationType() === "POP";
  const navigate = useNavigate();
  const record = (e: React.MouseEvent<HTMLAnchorElement>) => {
    remember(e,props.to);
    // Only the unmodified keyboard handoff requests focus. Preserve the export origin.
    if (e.defaultPrevented || e.detail !== 0 || e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey ||
        !props.to.includes("/review?") || !props.to.includes("&exportMaster=")) return;
    e.preventDefault();
    navigate(props.to, { state: { ...Object(props.state), focusMaster: props.to } });
  };
  const restore = (link: HTMLAnchorElement | null) => {
    restoreRetry(link,retry);
    const departure = departures.get(page);
    if (!link || !back || departure?.key !== key || departure.to !== props.to) return;
    departures.delete(page);
    if (document.activeElement === document.body || document.activeElement?.id === "main")
      link.focus();
  };
  return inline ?
    <Link to={props.to} state={props.state} onClick={record} ref={restore}>{props.children}</Link> :
    <ButtonLink {...props} onClick={record} ref={restore}/>;
}
export const renderKey=(slug:string,review:Review)=>["studio-render",slug,review.item_id,review.edit_version_id];

export function Checking() {
  const t = useLocalCopy();
  return <p role="status">{t("Проверяем версию…","Checking version…")}</p>;
}

export function ReviewTarget({slug,review,expected,report,origin,queueRetry}:{queueRetry?:RetryFocus;report?:ReportMaster;slug:string;review:Review;expected?:string;origin?:Execution}) {
  const t = useLocalCopy();
  const path = "/api/accounts/"+encodeURIComponent(slug)+"/content-items/"+encodeURIComponent(review.item_id);
  const master = useQuery({queryKey:renderKey(slug,review),gcTime:0,retry:false,
    queryFn:({signal})=>api<{approval_render:RenderStatus}>(path+"/approval-render","GET",undefined,{signal}),
    refetchInterval:q=>["QUEUED","RUNNING","RETRYING"].includes(q.state.data?.approval_render.state??"") ? 4000 : false});
  const status=master.data?.approval_render;
  const mismatch=master.isError || !status || !review.run_id || !review.item_id || !review.edit_version_id ||
    (expected && (status.state!=="READY" || status.artifact_id!==expected)) ||
    (status.edit_version_id && status.edit_version_id!==review.edit_version_id) ||
    (status.state==="READY" && (!status.artifact_id || status.edit_version_id!==review.edit_version_id));
  useEffect(()=>{
    if(!report || !expected || mismatch)return;
    report({artifact:expected,item:review.item_id,edit:review.edit_version_id,
      url:path+"/approval-renders/"+encodeURIComponent(expected)});
    return ()=>report(undefined);
  },[report,expected,mismatch,review.item_id,review.edit_version_id,path]);
  if(master.isPending)return <Checking/>;
  if(master.isError)return <>
    <p role="alert">{t("Не удалось загрузить статус мастера Review. Повторите проверку.",
      "Could not load the Review master status. Check again.")}</p>
    {queueRetry && <CheckAgain busy={master.isFetching} retry={queueRetry} check={()=>master.refetch({cancelRefetch:false})}/>}
  </>;
  if(mismatch)
    return <p role="alert" tabIndex={-1} ref={el=>restoreRetry(el,queueRetry)}>{t("Не удалось подтвердить версию Review.","Review version could not be verified.")}</p>;
  if(queueRetry && status.state!=="READY")
    return <p role="status" tabIndex={-1} ref={el=>restoreRetry(el,queueRetry)}>{t("Мастер пока недоступен. Проверьте статус в Workflow Studio.",
      "Master not available yet. Check its status in Workflow Studio.")}</p>;
  const target=new URLSearchParams({run:review.run_id, clip:review.item_id, exportEdit:review.edit_version_id});
  if(status.state==="READY")target.set("exportMaster",status.artifact_id!);
  return <ResultLink retry={queueRetry} icon={<Clapperboard />} to={accountPath(slug,"review")+"?"+target}
    state={origin && status.state==="READY" ? exportOrigin(origin) : undefined}>
    {status.state==="READY" ? t("Открыть мастер в Review","Open master in Review") : t("Открыть выпуск в Review","Open entry in Review")}
  </ResultLink>;
}
