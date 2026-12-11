import {useId,useRef,useState} from "react";
import type {PointerEvent} from "react";
import {horizontalFraming,STAGE_LIMIT_METRES} from "./stageFraming";
import type {Message,Shot,StageLayout,StagePoint,StageTarget} from "./types";

type Marker = StageTarget|"camera";
const pixel=(n:number)=>200+45*n;
const metre=(n:number)=>Math.max(-STAGE_LIMIT_METRES,Math.min(STAGE_LIMIT_METRES,Math.round((n-200)/4.5)/10));
const coordinate=(point:StagePoint)=>[pixel(point.x),pixel(point.z)].join(",");

export function StageEditor({shot,ratio,second,onChange,t}:{
  shot:Shot;ratio:string;second:boolean;onChange:(value:StageLayout|null)=>void;t:Message;
}) {
  const [selected,setSelected]=useState<Marker>("primary");
  const stageClip=useId();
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
  const activeActor=active==="primary"||active==="secondary"?stage[active]:undefined;
  const target=stage[stage.focus]!, camera=stage.camera;
  const framing=shot.sensor?horizontalFraming(camera,target,ratio,shot.lens_mm):null;
  const frameLabels={
    inside:t("В кадре по горизонтали","Within horizontal frame"),
    outside:t("За боковой границей","Outside side boundary"),
    behind:t("На уровне камеры или позади неё","At or behind camera"),
  };
  const moveMarker=(marker:Marker,next:StagePoint)=>onChange({...stage,[marker]:{...stage[marker],...next}});
  function movePointer(event:PointerEvent<SVGSVGElement>, marker:Marker){
    const matrix=event.currentTarget.getScreenCTM();
    if(!matrix || !stage)return;
    const p=new DOMPoint(event.clientX,event.clientY).matrixTransform(matrix.inverse());
    moveMarker(marker,{x:metre(p.x),z:metre(p.y)});
  }
  return <fieldset><legend>{t("Расстановка сцены","Stage placement")}</legend>
    <label>{t("Переместить","Move marker")}<select value={active} onChange={e=>setSelected(e.target.value as Marker)}>
      {markers.map(k=><option key={k} value={k}>{labels[k]}</option>)}</select></label>
    <svg viewBox="0 0 400 400" style={{width:"100%",maxWidth:400,display:"block",background:"#182b33",touchAction:"none"}}
      aria-label={t("План сцены сверху","Stage plan from above")} onPointerDown={e=>{
        if(!e.isPrimary || e.button!==0)return;
        const hit=(e.target as Element).closest("[data-marker]")?.getAttribute("data-marker") as Marker|null;
        const marker=hit??active;
        if(hit)setSelected(hit);else movePointer(e,marker);
        drag.current={id:e.pointerId,marker};
        e.currentTarget.setPointerCapture(e.pointerId);
      }} onPointerMove={e=>{
        if(drag.current?.id===e.pointerId)movePointer(e,drag.current.marker);
      }} onLostPointerCapture={()=>{drag.current=null}}>
      {Array.from({length:9},(_,i)=>{const p=pixel(i-4);return <path key={i} d={`M20 ${p}h360 M${p} 20v360`} stroke="#43606a"/>})}
      {framing && <>
        <defs><clipPath id={stageClip}><rect x="20" y="20" width="360" height="360"/></clipPath></defs>
        <polygon points={[camera,framing.left,framing.right].map(coordinate).join(" ")}
          clipPath={`url(#${stageClip})`} fill="#d9a955" fillOpacity=".25"/>
      </>}
      <line x1={pixel(camera.x)} y1={pixel(camera.z)} x2={pixel(target.x)} y2={pixel(target.z)} stroke="#f8ce81"/>
      {markers.map(k=>{const p=stage[k]!;
        const facing=k==="primary"||k==="secondary"?stage[k]?.facing_deg:null;
        return <g key={k} data-marker={k}>
        {facing!=null&&<path d="M0 5V21m-4-4 4 4 4-4"
          transform={`translate(${pixel(p.x)} ${pixel(p.z)}) rotate(${-facing})`}
          data-facing={facing} fill="none" stroke="#fff" strokeWidth="2" aria-hidden="true"/>}
        <circle cx={pixel(p.x)} cy={pixel(p.z)} r={7} fill={active===k?"#ffd079":"#8dd7d2"}/>
        <text x={pixel(p.x)+(p.x>0?-9:9)} y={pixel(p.z)-8} textAnchor={p.x>0?"end":"start"} fill="white" fontSize="12">
          {k==="prop"?stage.prop_name:labels[k]}</text></g>})}
    </svg>
    {framing && <ul aria-label={t("Метки в горизонтальной проекции","Horizontal framing of markers")}>
      {markers.filter(k=>k!=="camera").map(k=><li key={k}>
        {k==="prop"?stage.prop_name||labels.prop:labels[k]} · {frameLabels[framing.position(stage[k]!)]}
      </li>)}
    </ul>}
    <p>{t("Выберите метку и точку на плане или задайте координаты в метрах.","Select a marker and a spot on the plan, or enter its coordinates in metres.")}</p>
    {(["x","z"] as const).map(axis=><label key={axis}>{axis.toUpperCase()} {t("метры","metres")}
      <input type="number" min={-STAGE_LIMIT_METRES} max={STAGE_LIMIT_METRES} step="0.1" value={point[axis]} onChange={e=>{
        const n=e.currentTarget.valueAsNumber;if(Number.isFinite(n)&&Math.abs(n)<=STAGE_LIMIT_METRES)moveMarker(active,{...point,[axis]:n});
      }}/></label>)}
    {activeActor&&<>
      <label>{t("Разворот, °","Facing, °")}
        <input type="number" min={0} max={359} step={1} value={activeActor.facing_deg??""}
          placeholder={t("Не задан","Unspecified")} onChange={event=>{
            const input=event.currentTarget;
            const degrees=input.valueAsNumber;
            if(input.value===""&&!input.validity.badInput)onChange({...stage,[active]:{...activeActor,facing_deg:null}});
            else if(Number.isInteger(degrees)&&degrees>=0&&degrees<360)
              onChange({...stage,[active]:{...activeActor,facing_deg:degrees}});
          }}/>
      </label>
      <p>{t("0° — вниз по плану (+Z), 90° — вправо (+X).","0° points down the plan (+Z) and 90° points right (+X).")}</p>
    </>}
    <label>{t("Название предмета","Prop name")}<input value={stage.prop_name} maxLength={100}
      onChange={e=>onChange({...stage,prop_name:e.target.value})}/></label>
    {second&&!stage.secondary&&<button type="button" onClick={()=>onChange({...stage,secondary:{x:2,z:-2}})}>
      {t("Разместить второго персонажа","Place secondary character")}</button>}
    <label>{t("Цель камеры","Camera focus")}<select value={stage.focus} onChange={e=>onChange({...stage,focus:e.target.value as StageTarget})}>
      {markers.filter(k=>k!=="camera").map(k=><option key={k} value={k}>{labels[k]}</option>)}</select></label>
    <button type="button" onClick={()=>onChange(null)}>{t("Убрать расстановку","Remove stage placement")}</button>
  </fieldset>;
}
