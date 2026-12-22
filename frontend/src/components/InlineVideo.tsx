import { useEffect, useRef } from "react";

/** Local preview. A hidden tab or a scrolled-away viewer must never keep playing. */
export function InlineVideo({url, label, poster, stop, onError, start = false}: {
  url: string; label: string; poster?: string; stop?: () => void; onError?: () => void; start?: boolean;
}) {
  const media=useRef<HTMLVideoElement>(null);
  useEffect(()=>{
    const v=media.current;
    if(!v)return;
    const observer=new IntersectionObserver(([entry])=>{if(!entry?.isIntersecting)v.pause()});
    const hide=()=>{if(document.hidden)v.pause()};
    observer.observe(v);
    document.addEventListener("visibilitychange",hide);
    return ()=>{v.pause();observer.disconnect();document.removeEventListener("visibilitychange",hide)};
  },[url]);
  return <video ref={media} aria-label={label} controls playsInline muted autoPlay={start} preload="none"
    src={url} poster={poster} onPlay={stop} onError={onError} />;
}
