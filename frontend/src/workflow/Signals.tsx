import { createContext, memo, useContext, useEffect, useRef, type RefObject } from "react";
import { Link } from "react-router-dom";
import type { exportOrigin } from "../review/ExportOrigin";
import { BaseEdge, getSmoothStepPath, type Edge, type EdgeProps } from "@xyflow/react";
import { transfers, type Frame, type Phase } from "./executionFrame";
import type { Text } from "./graph";
import { ListOrdered, CheckCircle2, Circle, CircleHelp, CirclePause, Clock3, Hand, Loader, RefreshCcw, SkipForward, XCircle, TriangleAlert } from "lucide-react";

const statuses = {
  unknown:[CircleHelp,"Нет привязки","Not linked"], idle:[Circle,"Не запущено","Not started"],
  waiting:[Clock3,"Ожидание","Waiting"], leased:[Hand,"Принято","Accepted"],
  running:[Loader,"Выполняется","Running"], done:[CheckCircle2,"Завершено","Completed"],
  error:[TriangleAlert,"Ошибка","Failed"], paused:[CirclePause,"Пауза","Paused"],
  cancelled:[XCircle,"Отменено","Cancelled"], skipped:[SkipForward,"Пропущено","Skipped"],
  reused:[RefreshCcw,"Готовый результат","Reused result"]
} as const;

export const QueueOrigin = createContext<{
  state:ReturnType<typeof exportOrigin>;
  remember:(e:React.MouseEvent<HTMLAnchorElement>,to:string)=>void;
} | undefined>(undefined);

export function StageLabel({phase,t,href,detail}:{phase:Phase;t:Text;href?:string;detail?:string}){
  const origin=useContext(QueueOrigin);
  const [Icon,ru,en]=statuses[phase];
  const text=<><Icon size={14} aria-hidden/>{t(ru,en)}</>;
  const title=t("Задание в очереди","Queue job");
  const link={title, "aria-label":title+" · "+(detail||t(ru,en)),className:"nodrag nopan nokey"};
  return <span title={detail} className="wf-state">{text}
    {href && (origin && phase!=="reused" ?
      <Link to={href} state={origin.state} onClick={e=>origin.remember(e,href)} {...link}><ListOrdered size={16}/></Link> :
      <a href={href} {...link}><ListOrdered size={16}/></a>)}
  </span>;
}

type Wire = Edge<{phase:Phase; moving:boolean; selected:boolean; observed?:number}>;
export const SignalEdge=memo(function SignalEdge(p:EdgeProps<Wire>){
  const [path]=getSmoothStepPath(p);
  return <g className="wf-runtime-edge" data-state={p.data?.phase} data-selected={p.data?.selected} data-wire={p.id} data-observed={p.data?.observed}>
    <BaseEdge id={p.id} path={path} style={p.style}/>
    {p.data?.phase!=="unknown" && <path className="wf-transfer" pathLength="100" d={path} fill="none" pointerEvents="none" opacity="0"/>}
    {p.data?.moving && <path pathLength="100" className="wf-signal" d={path} fill="none" pointerEvents="none"/>}
  </g>;
});

// One visibility observer per board. No React updates or timers per frame.
export function useSignals(root:RefObject<HTMLDivElement|null>,frame:Frame|undefined,motion:boolean) {
  const last=useRef<Frame>(undefined);
  useEffect(()=>{
    const box=root.current;
    if(!box)return;
    const visibility=()=>{
      box.toggleAttribute("data-hidden",document.hidden);
      if(document.hidden){
        last.current=undefined;
        box.querySelectorAll(".wf-transfer,.react-flow__handle").forEach(e=>e.getAnimations().forEach(a=>a.cancel()));
      }
      box.querySelectorAll<HTMLMediaElement>("video,audio").forEach(v=>{if(document.hidden)v.pause();});
    };
    visibility();
    document.addEventListener("visibilitychange",visibility);
    const inView=new Set<Element>();
    const observer=new IntersectionObserver(entries=>{
      for(const row of entries){
        row.target.toggleAttribute("data-offscreen",!row.isIntersecting);
        if(row.isIntersecting)inView.add(row.target);
        else { inView.delete(row.target); row.target.removeAttribute("data-lit"); }
        if(!row.isIntersecting)row.target.querySelectorAll<HTMLMediaElement>("video,audio").forEach(v=>v.pause());
      }
      // Budget visible work only. Panning must release slots from distant branches.
      let lines=0, cards=0;
      for(const el of inView){
        const running=el.getAttribute("data-state")==="running";
        el.toggleAttribute("data-lit",running && (el.classList.contains("wf-runtime-edge") ? ++lines<=8 : ++cards<=8));
      }
    });
    let tracked=new Set<Element>();
    const observe=()=>{
      const next=new Set(box.querySelectorAll('.wf-runtime-edge[data-state="running"], .wf-tile[data-state="running"], .wf-tile:has(video,audio)'));
      for(const el of tracked)if(!next.has(el)){
        observer.unobserve(el);inView.delete(el);el.removeAttribute("data-lit");
      }
      for(const el of next)if(!tracked.has(el))observer.observe(el);
      tracked=next;
    };
    const changes=new MutationObserver(records=>{
      if(records.some(r=>r.type==="attributes" || [...r.addedNodes,...r.removedNodes].some(n=>
        n instanceof Element && (n.matches(".wf-runtime-edge,.wf-tile,video,audio") || n.querySelector(".wf-runtime-edge,.wf-tile,video,audio")))))observe();
    });
    changes.observe(box,{subtree:true,childList:true,attributes:true,attributeFilter:["data-state"]});
    observe();
    return ()=>{changes.disconnect();observer.disconnect();document.removeEventListener("visibilitychange",visibility)};
  },[root]);
  useEffect(()=>{
    const old=last.current;
    last.current=motion && !document.hidden ? frame:undefined;
    const el=root.current;
    if(!frame || !motion || !el || document.hidden || matchMedia("(prefers-reduced-motion: reduce)").matches)return;
    const pending=new Set(transfers(old,frame).slice(0,8));
    if(!pending.size)return;
    const pulses:Animation[]=[];
    // Controlled React Flow edges may still be showing the preceding snapshot
    // when the parent effect runs. Wait for this observation, never replay later.
    const observer=new MutationObserver(emit);
    observer.observe(el,{subtree:true,childList:true,attributes:true,attributeFilter:["data-observed"]});
    const expiry=setTimeout(()=>observer.disconnect(),350);
    const tick=String(frame.updated);
    const box=el;
    function emit(){
      if(document.hidden){observer.disconnect();return;}
      for(const id of pending){
        const line=box.querySelector<SVGGElement>('[data-wire="'+CSS.escape(id)+'"][data-observed="'+tick+'"]');
        if(!line)continue;
        pending.delete(id);
        const flash=line.querySelector<SVGPathElement>(".wf-transfer");
        if(!flash || line.hasAttribute("data-offscreen"))continue;
        const rect=line.getBoundingClientRect(), bounds=box.getBoundingClientRect();
        if(rect.right<bounds.left || rect.left>bounds.right || rect.top>bounds.bottom || rect.bottom<bounds.top)continue;
        const pulse=flash.animate([{opacity:1,strokeDashoffset:"14"},{opacity:1,strokeDashoffset:"-100"}],{duration:760});
        pulses.push(pulse);
        line.toggleAttribute("data-handoff",true);
        pulse.onfinish=pulse.oncancel=()=>line.removeAttribute("data-handoff");
        const [from,to]=JSON.parse(id) as string[];
        for(const [node,port] of [[from,"source"],[to,"target"]]){
          const handle=box.querySelector('[data-id="'+CSS.escape(node!)+'"] .react-flow__handle.'+port);
          if(handle)pulses.push(handle.animate([{boxShadow:"0 0 0 1px #ff854c"},{boxShadow:"0 0 0 7px #ff854c00"}],{duration:380,delay:port==="source"?0:380}));
        }
      }
      if(!pending.size)observer.disconnect();
    }
    emit();
    return ()=>{clearTimeout(expiry);observer.disconnect();pulses.forEach(a=>a.cancel())};
  },[root,frame?.identity,frame?.updated,motion]);
}
