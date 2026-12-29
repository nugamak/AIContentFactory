import { useState } from "react";
import { AlertCircle, Play } from "lucide-react";
import type { Preview } from "./executionFrame";
import type { Text } from "./graph";

// Local, session-only poster. Never sample or rewrite a server master.
export function readPoster(url: string, ready: (poster:string)=>void) {
  const video=document.createElement("video");
  const stop=()=>{video.onloadeddata=video.onerror=null;video.removeAttribute("src");video.load()};
  video.muted=true;
  video.onloadeddata=()=>{
    try {
      const canvas=document.createElement("canvas");
      const scale=Math.min(1,360/video.videoWidth,240/video.videoHeight);
      canvas.width=Math.max(1,Math.round(video.videoWidth*scale));
      canvas.height=Math.max(1,Math.round(video.videoHeight*scale));
      const ctx=canvas.getContext("2d");
      if(ctx) {
        ctx.drawImage(video,0,0,canvas.width,canvas.height);
        ready(canvas.toDataURL("image/jpeg",.88));
      }
    } finally { stop(); }
  };
  video.onerror=stop;
  video.src=url;
  return stop;
}

const origins = {
  local:["Локальное превью","Local preview"], reference:["Референс","Reference"],
  intermediate:["Сборка","Edit"], final:["Мастер","Master"], previous:["Прошлый результат","Previous result"]
} as const;

export function mediaLabel(media:Preview,t:Text) {
  const [ru,en]=origins[media.origin??"local"];
  return t(ru,en)+(media.version?" · v"+media.version:"");
}

export function onlyPlayer(player:HTMLMediaElement) {
  player.closest(".wf")?.querySelectorAll<HTMLMediaElement>("video,audio").forEach(other=>{
    if(other!==player && !other.paused)other.pause();
  });
}

export function MediaPreview({media:m,t}:{media:Preview;t:Text}) {
  const [open,show]=useState(false);
  const [error,fail]=useState(false);
  const label=mediaLabel(m,t);
  const controls="nodrag nopan nokey";
  const poster=m.video?m.poster:m.url;
  return <section className={"wf-media"+(open || m.audio?" "+controls:"")} aria-label={label}
    onDoubleClick={e=>e.stopPropagation()} onKeyDown={e=>e.stopPropagation()}>
    {error ? <span><AlertCircle size={16}/> {t("Файл недоступен","Media unavailable")}</span> :
      m.audio ? <audio controls preload="none" aria-label={label} src={m.url} onError={()=>fail(true)}/> :
      m.video && open ?
        <video ref={el=>{if(el && !el.hasAttribute("data-opened")){
          el.dataset.opened="";el.focus({preventScroll:true});void el.play().catch(()=>{});
        }}} muted controls playsInline aria-label={label} src={m.url} poster={m.poster} onError={()=>fail(true)}/> :
        <>
          {poster && <img alt={label} src={poster} draggable={false} loading="lazy"
            onLoad={e=>e.currentTarget.classList.add("ready")}
            onError={e=>{if(m.video)e.currentTarget.hidden=true;else fail(true)}}/>}
          {m.video && <button className={controls} type="button" aria-label={t("Смотреть","Play")+" · "+label}
            onClick={e=>{e.stopPropagation();show(true)}}><Play size={16} fill="currentColor"/>{!poster && "MP4"}</button>}
        </>}
  </section>;
}
