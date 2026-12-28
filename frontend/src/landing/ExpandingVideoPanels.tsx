"use client";

import { useEffect, useRef, useState, type CSSProperties, type KeyboardEvent } from "react";

export type VideoPanel = {
  id: string;
  title: string;
  category: string;
  shortLabel?: string;
  poster: string;
  src: string;
  duration?: number;
  /** Focal point for the collapsed poster, e.g. "65% 40%". */
  position?: string;
};

const english = {
  heading: "In motion", label: "Selected clips", play: "Play", pause: "Pause",
  previous: "Previous clip", next: "Next clip", unavailable: "Video unavailable",
  source: "Local previews", seconds: "s", locale: "en",
};
export type VideoPanelCopy = Partial<typeof english>;
export type ExpandingVideoPanelsProps = {
  items: readonly VideoPanel[];
  copy?: VideoPanelCopy;
  initialIndex?: number;
  /** Milliseconds per panel. Use zero to disable automatic switching. */
  intervalMs?: number;
  transitionMs?: number;
  expandedFlex?: number;
  autoplay?: boolean;
  className?: string;
};

const css = `
.kdvp{width:100%;height:100%;container-type:size;background:#11131b;color:#f6f7fb;isolation:isolate;font-family:"Geist",var(--font-sans,system-ui)}
.kdvp *{box-sizing:border-box}
.kdvp button{font:inherit;color:inherit;appearance:none;cursor:pointer;background:none;padding:0;border:0;touch-action:manipulation}
.kdvp button:focus-visible{outline:3px solid #ff985f;outline-offset:3px;box-shadow:none}
.kdvp-main{height:100%;display:flex;flex-direction:column;gap:clamp(10px,3cqh,24px);padding:clamp(8px,1cqw,20px)}
.kdvp-top,.kdvp-tools,.kdvp-bottom,.kdvp-label{display:flex;align-items:center}
.kdvp-top,.kdvp-bottom{justify-content:space-between;gap:clamp(6px,1.3cqw,20px)}
.kdvp-top{flex-wrap:wrap}
.kdvp-label,.kdvp-meta,.kdvp-count,.kdvp-side,.kdvp-index{font:550 clamp(10px,1.04cqw,14px)/1.35 "Geist Mono",var(--font-mono,monospace);text-transform:uppercase;letter-spacing:.085em}
.kdvp-label{gap:clamp(6px,1cqw,15px);color:#ff935c}
.kdvp-label:before{content:"";width:clamp(20px,3.8cqw,58px);height:2px;background:#ff5800}
.kdvp-top h2{color:inherit;margin:clamp(4px,.9cqh,9px) 0 0;font:630 clamp(23px,min(4.5cqw,8cqh),72px)/1.09 "Geist",var(--font-sans,system-ui);letter-spacing:-.05em}
.kdvp-tools{gap:clamp(5px,.7cqw,12px)}
.kdvp-tools button{border:1px solid #575c68;border-radius:50%;display:grid;place-items:center;width:clamp(40px,4cqw,56px);aspect-ratio:1;background:linear-gradient(145deg,#2c303a,#171923)}
.kdvp-tools button:hover{border-color:#ff8a50}
.kdvp-tools button.kdvp-toggle{color:#11131b;border-color:#ff9b64;background:linear-gradient(150deg,#ff8747,#ff5800 74%)}
.kdvp-tools svg{width:46%;height:46%}
.kdvp-row{flex:1;min-height:0;display:flex;gap:clamp(5px,1cqw,16px)}
.kdvp .kdvp-panel{position:relative;min-width:0;min-height:0;flex:1 1 0;overflow:hidden;border-radius:clamp(12px,1.8cqw,30px);isolation:isolate;background:#20232d;transition:flex-grow var(--kdvp-time) cubic-bezier(.16,1,.28,1);text-align:left}
.kdvp .kdvp-panel[aria-pressed=true]{flex-grow:var(--kdvp-grow)}
.kdvp-panel:after,.kdvp-panel:before{content:"";position:absolute;inset:0;pointer-events:none;border-radius:inherit}
.kdvp-panel:before{z-index:1;background:linear-gradient(180deg,#07091166,transparent 26%,transparent 42%,#06070ce8)}
.kdvp-panel:after{z-index:2;border:1px solid #ffffff2e}
.kdvp-panel[aria-pressed=true]:after{border-color:#ffa06b96}
.kdvp-panel img,.kdvp-panel video{position:absolute;inset:0;width:100%;height:100%;max-width:none;object-fit:cover;pointer-events:none}
.kdvp-panel img{transform:scale(1.15);filter:saturate(.58) brightness(.66);transition:transform var(--kdvp-time) cubic-bezier(.16,1,.28,1)}
.kdvp-panel[aria-pressed=true] img{transform:scale(1);filter:none}
.kdvp-panel[aria-pressed=true] img,.kdvp-panel video{object-fit:contain;object-position:center!important;background:#0b0d13}
.kdvp-index,.kdvp-side,.kdvp-description{position:absolute;z-index:3;pointer-events:none}
.kdvp-index{top:clamp(12px,2.1cqw,36px);left:50%;transform:translateX(-50%);text-shadow:0 1px 5px #000}
.kdvp-panel[aria-pressed=true] .kdvp-index{left:clamp(16px,2.5cqw,44px);transform:none;display:flex;align-items:center;gap:8px}
.kdvp-panel[aria-pressed=true] .kdvp-index:before{content:"";width:clamp(7px,.7cqw,11px);aspect-ratio:1;border-radius:50%;background:#ff5800}
.kdvp-side{overflow:hidden;text-overflow:ellipsis;max-height:calc(100% - 102px);bottom:clamp(18px,2.5cqw,40px);left:50%;writing-mode:vertical-rl;transform:translateX(-50%) rotate(180deg);white-space:nowrap;letter-spacing:.12em;text-shadow:0 1px 4px #000}
.kdvp-description{overflow-wrap:anywhere;bottom:clamp(17px,2.5cqw,44px);left:clamp(16px,2.5cqw,44px);max-width:calc(100% - 32px);width:max-content;opacity:0;transform:translateY(clamp(10px,3cqh,30px))}
.kdvp-meta,.kdvp-title{display:block;color:white;text-shadow:0 1px 8px #0009}
.kdvp-title{font:620 clamp(23px,min(4.2cqw,8cqh),68px)/1.07 "Geist",var(--font-sans,system-ui);margin-top:clamp(5px,1.1cqh,15px);letter-spacing:-.05em;overflow-wrap:anywhere}
.kdvp-panel[aria-pressed=true] .kdvp-description{opacity:1;transform:none;transition:opacity .35s ease .18s, transform .48s cubic-bezier(.16,1,.28,1) .18s}
.kdvp-bottom{color:#bec3ce;font-size:clamp(12px,1.15cqw,16px);line-height:1.45}
.kdvp-count{white-space:nowrap;color:#e8eaed}
.kdvp-message{color:#ffbd96}
.kdvp-meta,.kdvp-title{overflow:hidden;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2}
.kdvp-meta{-webkit-line-clamp:1}
.kdvp-panel:focus-visible{z-index:4}
@container (max-width:650px) or (aspect-ratio < 1/1){
 .kdvp-row{flex-direction:column;gap:clamp(5px,1cqh,9px)}
 .kdvp .kdvp-panel{min-height:clamp(44px,7cqh,50px)}
 .kdvp .kdvp-panel[aria-pressed=true]{min-height:0}
 .kdvp-side{max-height:none;max-width:calc(100% - 80px);writing-mode:horizontal-tb;left:clamp(46px,12cqw,64px);top:50%;bottom:auto;transform:translateY(-50%)}
 .kdvp-index{top:50%;left:16px;transform:translateY(-50%)}
 .kdvp-panel[aria-pressed=true] .kdvp-index{top:15px}
 .kdvp-panel[aria-pressed=false]:before{background:#07091366}
 .kdvp-bottom{align-items:flex-start}
 .kdvp-label{font-size:clamp(10px,2.4cqw,13px)}
 .kdvp-top h2{font-size:clamp(19px,5.6cqw,34px)}
}
@container (max-height:405px){
 .kdvp-label,.kdvp-count{display:none}
 .kdvp-main{gap:6px;padding:5px}
 .kdvp .kdvp-panel{min-height:28px}
 .kdvp-description{bottom:9px}
 .kdvp-title{font-size:clamp(17px,4.6cqh,23px)}
 .kdvp-panel[aria-pressed=true] .kdvp-index{display:none}
 .kdvp-tools button{width:34px}
}
@media (prefers-reduced-motion:reduce){.kdvp .kdvp-panel,.kdvp .kdvp-panel img,.kdvp .kdvp-description{transition:none!important}}
`;

const ordinal = (index: number) => String(index + 1).padStart(2, "0");

/** Give the parent a definite height. Media remains local to the supplied URLs. */
export function ExpandingVideoPanels({
  items, copy, initialIndex = 2, intervalMs = 2800, transitionMs = 800,
  expandedFlex = 6, autoplay = true, className = "",
}: ExpandingVideoPanelsProps) {
  const count = items.length;
  const [picked, pick] = useState(initialIndex);
  const index = Math.max(0, Math.min(count - 1, Math.trunc(picked)));
  const current = items[index];
  const text = { ...english, ...copy };
  const host = useRef<HTMLElement>(null);
  const video = useRef<HTMLVideoElement>(null);
  const [visible, show] = useState(false);
  const [hovered, hover] = useState(false);
  const [focused, focus] = useState(false);
  const [reduced, reduce] = useState(true);
  const [mode, change] = useState<"auto" | "play" | "pause">("auto");
  const [failed, fail] = useState("");
  const running = visible && (mode === "play" || (mode === "auto" && autoplay && !reduced));
  const blocked = current?.src === failed;
  const cycle = count > 1 && running && !hovered && !focused && !reduced && intervalMs > 0;
  const advance = (n: number) => select((n + count) % count);

  useEffect(() => {
    const query = matchMedia("(prefers-reduced-motion: reduce)");
    const preference = () => {
      reduce(query.matches);
      change(previous => previous === "pause" ? previous : "auto");
    };
    preference();
    query.addEventListener("change", preference);
    return () => query.removeEventListener("change", preference);
  }, []);

  useEffect(() => {
    const node = host.current?.querySelector(".kdvp-panel[aria-pressed=true]");
    if (!node) return;
    let inView = false;
    const sync = () => show(inView && !document.hidden);
    const observer = new IntersectionObserver(entries => {
      const entry = entries[entries.length-1];
      inView = !!entry?.isIntersecting && entry.intersectionRatio >= .2;
      sync();
    }, { threshold: [0, .2] });
    observer.observe(node);
    document.addEventListener("visibilitychange", sync);
    return () => {
      observer.disconnect();
      document.removeEventListener("visibilitychange", sync);
    };
  }, [index, current?.id]);

  useEffect(() => {
    if (!cycle) return;
    const id = window.setTimeout(() => pick((index + 1) % count), Math.max(800, intervalMs));
    return () => clearTimeout(id);
  }, [cycle, index, count, intervalMs]);

  // A single attached source also bounds the decoder count on rapid switches.
  useEffect(() => {
    const el = video.current;
    if (!el) return;
    return () => {
      el.pause();
      el.removeAttribute("src");
      el.load();
    };
  }, [visible, current?.id, current?.src, index]);

  useEffect(() => {
    const el = video.current;
    if (!el || !current?.src) return;
    if (!running) {
      el.pause();
      return;
    }
    let disposed = false;
    const src = current.src;
    const problem = () => {
      if (disposed) return;
      change("pause");
      if (el.error) fail(src);
    };
    el.muted = true;
    el.addEventListener("error", problem);
    if (el.getAttribute("src") !== src || el.error) el.src = src;
    void el.play().catch(problem);
    return () => {
      disposed = true;
      el.removeEventListener("error", problem);
    };
  }, [running, current?.id, current?.src, index]);

  function select(i: number) {
    if (reduced && i !== index) change("auto");
    fail("");
    pick(i);
  }
  function navigate(event: KeyboardEvent<HTMLButtonElement>, i: number) {
    const next = ({ArrowRight:i+1,ArrowDown:i+1,ArrowLeft:i-1,ArrowUp:i-1,Home:0,End:count-1} as Record<string,number>)[event.key];
    if (next === undefined) return;
    event.preventDefault();
    const target = (next + count) % count;
    select(target);
    host.current?.querySelectorAll<HTMLButtonElement>(".kdvp-panel")[target]?.focus();
  }
  return <section ref={host} className={("kdvp " + className).trim()} aria-label={text.heading}
    style={{"--kdvp-time": Math.max(0,transitionMs)+"ms","--kdvp-grow":Math.max(1,expandedFlex)} as CSSProperties}
    onPointerEnter={e=>{ if(e.pointerType!=="touch") hover(true); }}
    onPointerLeave={()=>hover(false)} onPointerCancel={()=>hover(false)}
    onFocusCapture={()=>focus(true)} onBlurCapture={e=>{ if(!e.currentTarget.contains(e.relatedTarget)) focus(false); }}>
    <style>{css}</style>
    <div className="kdvp-main">
      <div className="kdvp-top">
        <div><div className="kdvp-label">{text.label}</div><h2>{text.heading}</h2></div>
        {!!current && <div className="kdvp-tools">
          <button type="button" aria-label={text.previous} disabled={count<2} onClick={()=>advance(index-1)}>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden><path d="M15 5l-7 7 7 7"/></svg>
          </button>
          <button type="button" className="kdvp-toggle" aria-label={running?text.pause:text.play}
            onClick={()=>{fail("");change(running?"pause":"play")}}>
            <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden><path d={running?"M5 4h5v16H5zm9 0h5v16h-5z":"M6 3l15 9-15 9z"}/></svg>
          </button>
          <button type="button" aria-label={text.next} disabled={count<2} onClick={()=>advance(index+1)}>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden><path d="M9 5l7 7-7 7"/></svg>
          </button>
        </div>}
      </div>
      <div className="kdvp-row">
        {items.map((item,i)=><button type="button" key={item.id} className="kdvp-panel" aria-pressed={i===index}
          aria-label={item.category+" · "+item.title} onKeyDown={e=>navigate(e,i)}
          onPointerEnter={e=>{if(e.pointerType==="mouse"&&!e.currentTarget.matches(":focus-visible")&&!host.current?.querySelector(":focus-visible")&&i!==index)select(i)}}
          onClick={()=>select(i)}>
          <img alt="" src={item.poster} style={{objectPosition:item.position}} decoding="async" loading="lazy"/>
          {i===index && visible && <video ref={video} poster={item.poster} muted loop playsInline preload="none" aria-hidden/>}
          <span className="kdvp-index">{ordinal(i)}</span>
          {i!==index && <span className="kdvp-side">{item.shortLabel ?? item.category}</span>}
          <span className="kdvp-description">
            <span className="kdvp-meta">{item.category}{item.duration ? "  /  "+item.duration.toLocaleString(text.locale,{maximumFractionDigits:1})+" "+text.seconds : ""}</span>
            <span className="kdvp-title">{item.title}</span>
          </span>
        </button>)}
      </div>
      <div className="kdvp-bottom"><span>{text.source}{blocked && <span className="kdvp-message" role="status"> · {text.unavailable}</span>}</span>
        {current && <span className="kdvp-count">{ordinal(index)} / {ordinal(count-1)}</span>}</div>
    </div>
  </section>;
}
export default ExpandingVideoPanels;
