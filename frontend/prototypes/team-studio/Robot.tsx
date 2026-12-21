import { useId, useRef } from "react";
import { KadrMark } from "../../src/brand/KadrDeck";
import "./robot.css";

type Props={ disabledMotion:boolean; look:number; open:()=>void; event:string; demo:boolean };
export function Robot({disabledMotion,look,open,event,demo}:Props){
  const button=useRef<HTMLButtonElement>(null);
  const id=useId().replaceAll(":","_");
  const paint=(name:string)=>"url(#"+id+name+")";
  return <button type="button" ref={button} className="kd-bot" data-quiet={disabledMotion}
    data-look={look} data-event={event} onClick={open} aria-label="KadrDeck · AI Copilot"
    onPointerMove={e=>{
      if(disabledMotion||e.pointerType!=="mouse")return;
      const b=e.currentTarget,box=b.getBoundingClientRect();
      const dx=Math.round(12*((e.clientX-box.left)/box.width-.5));
      if(b.style.getPropertyValue("--dx")!==dx+"px")b.style.setProperty("--dx",dx+"px");
    }} onPointerLeave={()=>button.current?.style.removeProperty("--dx")}>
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
    {demo && <small>DEMO · {event.toUpperCase()}</small>}
  </button>;
}
