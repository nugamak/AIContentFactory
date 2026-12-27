import { useEffect, useId, useRef, useState, type RefObject, type ReactNode } from "react";
import type { Job } from "../api/types";
import { guideEvent } from "./guideEvent";
import { KadrMark } from "../brand/KadrDeck";
import "./robot.css";

export type StageProps = {
  target: RefObject<HTMLButtonElement | null>;
  demo: boolean;
  quiet: boolean;
  event: ReturnType<typeof guideEvent>;
};

type Props = {
  stage?: (props: StageProps) => ReactNode;
  label?: string;
  caption?: ReactNode;
  disabledMotion: boolean; look: number; open: () => void; demo: boolean;
  jobs?: Job[]; account: string; observed?: number;
};
export function Robot({disabledMotion,look,open,demo,jobs,account,observed,stage,label,caption}:Props){
  const button=useRef<HTMLButtonElement>(null);
  const last=useRef<Job[]>(undefined);
  const [event,signal]=useState<ReturnType<typeof guideEvent>>("idle");
  const [expired,expire]=useState(false);
  useEffect(()=>{
    const remaining = (observed ?? 0) + 30000 - Date.now();
    expire(!demo && remaining <= 0);
    if (demo || remaining <= 0) return;
    const timer=setTimeout(()=>expire(true),remaining);
    return ()=>clearTimeout(timer);
  },[observed,demo]);
  const quiet=disabledMotion || expired;
  useEffect(()=>{
    const next=quiet ? undefined : jobs;
    const state=guideEvent(account,last.current,next);
    last.current=next;
    signal(state);
    if(state==="done" || state==="error"){
      const timer=setTimeout(()=>signal("idle"),1100);
      return ()=>clearTimeout(timer);
    }
  },[jobs,account,quiet]);
  const reset=()=>{
    button.current?.style.removeProperty("--dx");
    button.current?.style.removeProperty("--dy");
  };
  useEffect(()=>{ if(quiet)reset(); },[quiet]);
  const id=useId().replaceAll(":","_");
  const paint=(name:string)=>"url(#"+id+name+")";
  return <button type="button" ref={button} className="kd-bot" data-quiet={quiet}
    data-look={look} data-event={event} onClick={open} aria-label={label ?? "KadrDeck · AI Copilot"}
    onPointerMove={e=>{
      if(stage||quiet||e.pointerType!=="mouse"||e.buttons)return;
      // The button is the only hit target. Five horizontal stops avoid
      // retargeting the SVG transitions on every pixel of a mouse move.
      const b=e.currentTarget;
      const dx=String(3*Math.round(4*(e.nativeEvent.offsetX/b.clientWidth-.5)));
      const dy=String(4*Math.round(2*(e.nativeEvent.offsetY/b.clientHeight-.5)));
      if(b.style.getPropertyValue("--dx")!==dx)b.style.setProperty("--dx",dx);
      if(b.style.getPropertyValue("--dy")!==dy)b.style.setProperty("--dy",dy);
    }} onPointerLeave={reset} onPointerCancel={reset}>
    <svg viewBox="0 0 300 210" aria-hidden="true">
      <defs>
        <radialGradient id={id+"body"} cx="39%" cy="20%" r="80%">
          <stop stopColor="#abb4c4"/><stop offset=".18" stopColor="#737c8d"/>
          <stop offset=".52" stopColor="#303441"/><stop offset=".8" stopColor="#141722"/>
          <stop offset=".94" stopColor="#434452"/><stop offset="1" stopColor="#0d0e16"/>
        </radialGradient>
        <linearGradient id={id+"edge"} x2=".9" y2="1">
          <stop stopColor="#ff854c"/><stop offset=".2" stopColor="#e8eaed"/>
          <stop offset=".45" stopColor="#282a35"/><stop offset=".73" stopColor="#abb1c0"/><stop offset="1" stopColor="#ff5800"/>
        </linearGradient>
        <linearGradient id={id+"glass"} x2=".25" y2="1">
          <stop stopColor="#565966"/><stop offset=".42" stopColor="#171921"/><stop offset=".45" stopColor="#090a0d"/><stop offset="1" stopColor="#11141a"/>
        </linearGradient>
        <path id={id+"shell"} d="M56 96C56 47 93 16 151 16S245 49 245 96C245 156 203 186 151 186S56 156 56 96Z"/>
      </defs>
      <ellipse cx="151" cy="197" rx="67" ry="5" fill="#06080e" opacity=".58"/>
      {[-1,1].map(side=><g key={side} transform={side===1?"translate(300 0) scale(-1 1)":""}>
        <path d="M82 124L43 107L30 137" stroke={paint("edge")} strokeWidth="14" fill="none"/>
        <g className={side===1?"arm right":"arm left"}>
          <circle cx="40" cy="113" r="20" fill={paint("body")} stroke={paint("edge")} strokeWidth="2"/>
          <circle cx="40" cy="113" r="7" stroke="#ff5800" strokeWidth="3" fill="#11131b"/>
          <path d="M36 124L26 153" stroke="#090a12" strokeWidth="13"/>
          <rect x="10" y="126" width="38" height="37" rx="16" stroke={paint("edge")} fill={paint("body")}/>
          {[17,28,39].map((x,i)=><path key={x} d={"M"+x+" 154q-5 12 3 "+(i===1?17:11)} stroke={paint("edge")} strokeWidth="7" fill="none" strokeLinecap="round"/>)}
        </g>
      </g>)}
      <g className="kd-shell">
        <use href={"#"+id+"shell"} fill={paint("body")} stroke={paint("edge")} strokeWidth="3"/>
        <path d="M81 63Q143 -8 220 65Q148 7 81 63" fill="#ffffff85"/>
        <path d="M67 117C78 167 215 174 233 115" stroke="#ff5800" fill="none" strokeWidth="2.4"/>
        <path d="M73 87Q75 65 101 65Q150 59 201 65Q226 66 228 87L225 108Q223 134 196 137Q150 145 104 137Q77 133 74 108Z"
          fill={paint("glass")} stroke={paint("edge")} strokeWidth="3"/>
        <g className="kd-eyes">{[118,182].map(x=><g key={x}>
          <rect x={x-11} y="82" width="22" height="45" rx="11" fill="#ff580026"/>
          <rect x={x-6} y="87" width="12" height="34" rx="6" fill="#ff5800"/>
          <rect x={x-3} y="90" width="5" height="14" rx="3" fill="#ffba98"/></g>)}</g>
      </g>
    </svg>
    <KadrMark/>
    {stage?.({target:button, demo, quiet, event})}
    {caption}
    {demo && <small>DEMO</small>}
  </button>;
}
