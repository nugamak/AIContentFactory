import { useRef } from "react";
import { ArrowLeft, ArrowRight } from "lucide-react";
import type { ProvidersResponse } from "../api/types";
import { Poster } from "../workflow/Posters";
import { useI18n } from "../i18n";
import "./showcase.css";

export function ModelShowcase({p,value,choose}:{p:ProvidersResponse;value:string;choose:(id:string)=>void}) {
  const {lang,t}=useI18n();
  const l=(ru:string,en:string)=>lang==="ru"?ru:en;
  const strip=useRef<HTMLDivElement>(null);
  const items = ([
    ["video","Wan · ComfyUI",l("Видеодубль","Video take"),"story"],
    ["script","Qwen3",l("Сценарий","Script"),"cut"],
    ["voice","Piper",l("Озвучка","Voice"),"render"],
    ["edit","FFmpeg",l("Сборка MP4","MP4 assembly"),"story"],
  ] as const).map(([id,title,caption,art])=>({id,title,caption,art,
    state:l("На ПК · требуется проверка","Local · check required")}));
  const roles=p.roles.roles.map((role,i)=>{
    const provider=p.roles.providers.find(v=>v.id===role.provider);
    const model=p.roles.models.find(v=>v.provider===role.provider && v.id===role.model);
    const gateway=role.provider===p.gateway.id;
    const status=provider?.kind==="mock" ? "DEMO" :
      !provider?.available || gateway && p.gateway.state!=="CONNECTED" ? "NEEDS_SETUP" :
      model?.paid && !p.paid_calls_enabled ? "UNAVAILABLE" :
      model?.status==="active" && model.capabilities.includes(role.required_capability)
        ?l("По каталогу","Catalog match"):"UNAVAILABLE";
    const source=role.provider===p.gateway.id?"Cloud":provider?.kind ?? "—";
    return {id:role.role,title:model?.label||role.model,caption:t.enums.role[role.role]+" · "+t.enums.capability[role.required_capability],
      art:(["cut","render","story"] as const)[i%3]!,state:source+" · "+role.provider+" · "+status};
  });
  const cards=[...items,...roles];
  const move=(step:number)=>{
    const root=strip.current;
    if(!root) return;
    const target=Math.min(cards.length-1,Math.max(0,Array.from(root.children).findIndex(n=>n.getAttribute("aria-pressed")==="true")+step));
    const el=root.children[target] as HTMLButtonElement;
    choose(cards[target]!.id);el.focus({preventScroll:true});el.scrollIntoView({block:"nearest",inline:"nearest"});
  };
  return <section className="kd-models">
    <header>
      <span>{l("Выберите задачу для настройки","Select a task to configure")}</span>
      <button type="button" aria-label={l("Назад","Back")} onClick={()=>move(-1)}><ArrowLeft size={16}/></button>
      <button type="button" aria-label={l("Далее","Next")} onClick={()=>move(1)}><ArrowRight size={16}/></button>
    </header>
    <div ref={strip} className="kd-films" onKeyDown={e=>{
      if(["ArrowLeft","ArrowRight"].includes(e.key)){e.preventDefault();move(e.key==="ArrowLeft"?-1:1);}
    }}>
      {cards.map(({id,title,caption,state,art})=>
        <button type="button" key={id} onClick={()=>choose(id)} aria-pressed={value===id}>
          <Poster kind={art}/><span>{caption}</span><strong>{title}</strong><small>{state}</small>
        </button>)}
    </div>
    <small>{l("Иллюстрации условные. Цена запуска неизвестна. Выбор карточки открывает настройки.",
      "Illustrative artwork. Run cost unknown. Select a card for setup.")}</small>
  </section>;
}
