import {useId,useRef,useState} from "react";
import type {PointerEvent} from "react";
import type {Message,Shot,StageLayout,StagePoint,StageTarget} from "./types";

type Marker = StageTarget|"camera";
const pixel=(n:number)=>200+45*n;
const metre=(n:number)=>Math.max(-4,Math.min(4,Math.round((n-200)/4.5)/10));
const hitRadiusPx=12;
const nudgeByKey = new Map<string,{axis:keyof StagePoint; delta:number}>([
  ["ArrowLeft", {axis:"x",delta:-0.1}],
  ["ArrowRight", {axis:"x",delta:0.1}],
  ["ArrowUp", {axis:"z",delta:-0.1}],
  ["ArrowDown", {axis:"z",delta:0.1}],
]);

export function StageEditor({shot,ratio,second,onChange,t}:{
  shot:Shot;ratio:string;second:boolean;onChange:(value:StageLayout|null)=>void;t:Message;
}) {
  const instructions = useId();
  const coverageClip = useId();
  const [selected,setSelected]=useState<Marker>("primary");
  const drag=useRef<{id:number;marker:Marker}|null>(null);
  const stage=shot.stage;
  const labels={primary:t("Первый персонаж","Primary character"), secondary:t("Второй персонаж","Secondary character"),
    camera:t("Камера","Camera"),prop:t("Предмет","Prop")};
  if(!stage)return <button type="button" onClick={()=>onChange({primary:{x:-1,z:-1},prop:{x:1,z:0},
    prop_name:t("Фонарь","Lamp"),camera:{x:0,z:3},focus:"primary",...(second?{secondary:{x:2,z:-2}}:{})})}>
    {t("Добавить расстановку сцены","Add stage placement")}</button>;
  const markers:Marker[]=stage.secondary?["primary","secondary","prop","camera"]:["primary","prop","camera"];
  const active=markers.includes(selected)?selected:"primary";
  const point=stage[active]!;
  const target=stage[stage.focus]!, camera=stage.camera;
  const yaw=Math.atan2(target.x-camera.x,camera.z-target.z);
  const [rw,rh]=ratio.split(":").map(Number);
  const gate=rw&&rh?Math.min(36,24*rw/rh):0;
  const lens=shot.lens_mm??0;
  const slope=shot.sensor && lens>0 && (target.x!==camera.x || target.z!==camera.z)?gate/(2*lens):0;
  const outside=slope>0?markers.filter((marker):marker is StageTarget=>{
    if(marker==="camera")return false;
    const point=stage[marker]!;
    const dx=point.x-camera.x, dz=point.z-camera.z;
    const depth=dx*Math.sin(yaw)-dz*Math.cos(yaw);
    const lateral=dx*Math.cos(yaw)+dz*Math.sin(yaw);
    return depth<=0 || Math.abs(lateral)>depth*slope+1e-9;
  }):[];
  // Continue both sides past the farthest possible marker in the 8 m square.
  const farDepth=8*Math.SQRT2;
  const edge=(side:number)=>{
    const lateral=side*farDepth*slope;
    return [pixel(camera.x+farDepth*Math.sin(yaw)+lateral*Math.cos(yaw)),
      pixel(camera.z-farDepth*Math.cos(yaw)+lateral*Math.sin(yaw))].join(",");
  };
  const move=(marker:Marker,next:StagePoint)=>onChange({...stage,[marker]:next});
  function movePointer(event:PointerEvent<SVGSVGElement>, marker:Marker){
    const matrix=event.currentTarget.getScreenCTM();
    if(!matrix || !stage)return;
    const p=new DOMPoint(event.clientX,event.clientY).matrixTransform(matrix.inverse());
    move(marker,{x:metre(p.x),z:metre(p.y)});
  }
  return <fieldset><legend>{t("Расстановка сцены","Stage placement")}</legend>
    <label>{t("Переместить","Move marker")}<select value={active} onChange={e=>setSelected(e.target.value as Marker)}>
      {markers.map(k=><option key={k} value={k}>{labels[k]}</option>)}</select></label>
    <svg className="stage-map" viewBox="0 0 400 400" style={{width:"100%",maxWidth:400,display:"block",background:"#182b33",touchAction:"none"}}
      aria-label={t("План сцены сверху","Stage plan from above")} onPointerDown={e=>{
        if(!e.isPrimary || e.button!==0)return;
        let hit=(e.target as Element).closest("[data-marker]")?.getAttribute("data-marker") as Marker|null;
        const matrix=hit?null:e.currentTarget.getScreenCTM();
        if(matrix){
          // Measure in CSS pixels and preserve the foreground marker when targets overlap.
          let closest=hitRadiusPx ** 2;
          for(const marker of markers){
            const position=stage[marker]!;
            const center=new DOMPoint(pixel(position.x),pixel(position.z)).matrixTransform(matrix);
            const distance=(e.clientX-center.x) ** 2+(e.clientY-center.y) ** 2;
            if(distance<=closest){hit=marker;closest=distance;}
          }
        }
        const marker=hit??active;
        if(hit)setSelected(hit);else movePointer(e,marker);
        drag.current={id:e.pointerId,marker};
        e.currentTarget.setPointerCapture(e.pointerId);
      }} onPointerMove={e=>{
        if(drag.current?.id===e.pointerId)movePointer(e,drag.current.marker);
      }} onLostPointerCapture={()=>{drag.current=null}}>
      {Array.from({length:9},(_,i)=>{const p=pixel(i-4);return <path key={i} d={`M20 ${p}h360 M${p} 20v360`} stroke="#43606a"/>})}
      {slope>0 && <>
        <defs><clipPath id={coverageClip}>
          <rect x={pixel(-4)} y={pixel(-4)} width={pixel(4)-pixel(-4)} height={pixel(4)-pixel(-4)}/>
        </clipPath></defs>
        <polygon points={`${pixel(camera.x)},${pixel(camera.z)} ${edge(-1)} ${edge(1)}`}
          clipPath={`url(#${coverageClip})`} pointerEvents="none" fill="#d9a955" fillOpacity=".25"/>
      </>}
      <line x1={pixel(camera.x)} y1={pixel(camera.z)} x2={pixel(target.x)} y2={pixel(target.z)} stroke="#f8ce81"/>
      {markers.map(k=>{const p=stage[k]!;return <g key={k} data-marker={k}
        role="group" tabIndex={0} aria-label={k==="prop"?stage.prop_name||labels.prop:labels[k]} aria-describedby={instructions}
        onFocus={()=>setSelected(k)} onKeyDown={e=>{
          const nudge=nudgeByKey.get(e.key);
          if(!nudge || e.altKey || e.ctrlKey || e.metaKey)return;
          e.preventDefault();
          const {axis,delta}=nudge;
          const next=Math.max(-4,Math.min(4,Math.round((p[axis]+delta)*10)/10));
          if(next!==p[axis])move(k,{...p,[axis]:next});
        }}>
        <circle cx={pixel(p.x)} cy={pixel(p.z)} r={7} fill={active===k?"#ffd079":"#8dd7d2"}/>
        <text x={pixel(p.x)+(p.x>0?-9:9)} y={pixel(p.z)-8} textAnchor={p.x>0?"end":"start"} fill="white" fontSize="12">
          {k==="prop"?stage.prop_name:labels[k]}</text></g>})}
    </svg>
    <div role="status">{outside.length>0&&<p>
      {t("Метки вне горизонтального угла обзора","Markers outside the horizontal field of view")} · {outside.map(
        marker=>marker==="prop"?stage.prop_name||labels.prop:labels[marker]
      ).join(", ")}
    </p>}</div>
    <p id={instructions}>{t("Выберите метку и точку на плане, используйте стрелки на сфокусированной метке или задайте координаты в метрах.",
      "Select a marker and a spot on the plan, use the arrow keys on a focused marker, or enter its coordinates in metres.")}</p>
    {(["x","z"] as const).map(axis=><label key={axis}>{axis.toUpperCase()} {t("метры","metres")}
      <input type="number" min={-4} max={4} step="0.1" value={point[axis]} onChange={e=>{
        const n=e.currentTarget.valueAsNumber;if(Number.isFinite(n)&&Math.abs(n)<=4)move(active,{...point,[axis]:n});
      }}/></label>)}
    <label>{t("Название предмета","Prop name")}<input value={stage.prop_name} maxLength={100}
      onChange={e=>onChange({...stage,prop_name:e.target.value})}/></label>
    {second&&!stage.secondary&&<button type="button" onClick={()=>onChange({...stage,secondary:{x:2,z:-2}})}>
      {t("Разместить второго персонажа","Place secondary character")}</button>}
    <label>{t("Цель камеры","Camera focus")}<select value={stage.focus} onChange={e=>onChange({...stage,focus:e.target.value as StageTarget})}>
      {markers.filter(k=>k!=="camera").map(k=><option key={k} value={k}>{labels[k]}</option>)}</select></label>
    <button type="button" onClick={()=>onChange(null)}>{t("Убрать расстановку","Remove stage placement")}</button>
  </fieldset>;
}
