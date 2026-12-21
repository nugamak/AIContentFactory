import { useEffect, useRef, useState, type CSSProperties, type PointerEvent } from "react";
import { ArrowLeft, ArrowRight, Expand, Minimize2, Pause, Play, RotateCcw, Clapperboard } from "lucide-react";
import { watchReels } from "../../src/landing/ReelWall";
import type { Reel } from "../../src/creative/reels";
import { snap } from "./private";
import "./arc.css";

interface Drag {
  id: number;
  start: number;
  y: number;
  x: number;
  at: number;
  speed: number;
  width: number;
  moved: boolean;
}

export function ReelArc({ items, lang }: {items: Reel[]; lang: "ru" | "en"}) {
  const t = (ru: string, en: string) => lang === "ru" ? ru : en;
  const [index, setIndex] = useState(0);
  const [series, setSeries] = useState(false);
  const [expanded, expand] = useState(false);
  const [quiet, calm] = useState(true);
  const stage = useRef<HTMLDivElement>(null);
  const drag = useRef<Drag | null>(null);
  const suppress = useRef(false);
  const current = items[index]!;
  const n = items.length;
  const label = current.title[lang];
  const start = t("Воспроизвести", "Play") + " · " + label;
  const change = (i: number) => {
    setSeries(false);
    setIndex(((i % n) + n) % n);
  };

  useEffect(() => {
    const mq = matchMedia("(prefers-reduced-motion: reduce), (max-width: 700px)");
    const update = () => {
      const nav = navigator as Navigator & {connection?: {saveData?: boolean}; deviceMemory?: number};
      const low = mq.matches || !!nav.connection?.saveData ||
        (nav.deviceMemory ?? 8) <= 4 || (nav.hardwareConcurrency || 8) <= 4;
      calm(low);
      if (low) setSeries(false);
    };
    update();
    mq.addEventListener("change", update);
    return () => mq.removeEventListener("change", update);
  }, []);

  useEffect(() => {
    const root = stage.current!;
    const media = root.querySelector("video")!;
    const stopSeries = () => { if (!media.ended) setSeries(false); };
    media.addEventListener("pause", stopSeries);
    const release = watchReels(root, true, () => setSeries(false), 410);
    const hide = () => {
      if (document.hidden) {
        setSeries(false);
        drag.current = null;
        root.removeAttribute("data-drag");
        root.style.removeProperty("--pull");
      }
    };
    document.addEventListener("visibilitychange", hide);
    return () => { media.removeEventListener("pause", stopSeries); release(); document.removeEventListener("visibilitychange", hide); };
  }, [current]);

  function begin(e: PointerEvent<HTMLDivElement>) {
    if (!e.isPrimary || e.button !== 0 || expanded) return;
    suppress.current = false;
    const width = e.currentTarget.querySelector("video")!.offsetWidth;
    drag.current = {id:e.pointerId, start:e.clientX, y:e.clientY, x:e.clientX,
      at:e.timeStamp, speed:0, width, moved:false};
  }
  function move(e: PointerEvent<HTMLDivElement>) {
    const d = drag.current;
    if (!d || d.id !== e.pointerId) return;
    const dx = e.clientX-d.start;
    const dy = e.clientY-d.y;
    if (!d.moved) {
      if (Math.max(Math.abs(dx), Math.abs(dy)) < 8) return;
      if (Math.abs(dy) >= Math.abs(dx)) { drag.current = null; return; }
      d.moved = true;
      suppress.current = true;
      e.currentTarget.setPointerCapture(d.id);
      e.currentTarget.dataset.drag = "";
      setSeries(false);
    }
    const dt = e.timeStamp-d.at;
    if (dt > 0) d.speed = (e.clientX-d.x)/dt;
    d.at = e.timeStamp;
    d.x = e.clientX;
    e.currentTarget.style.setProperty("--pull", String(Math.max(-1.6,Math.min(1.6,dx/d.width))));
  }
  function finish(e: PointerEvent<HTMLDivElement>) {
    const d = drag.current;
    if (!d || d.id !== e.pointerId) return;
    drag.current = null;
    const el = e.currentTarget;
    el.removeAttribute("data-drag");
    el.style.removeProperty("--pull");
    if (d.moved && e.type === "pointerup") {
      const step = snap(e.clientX-d.start, e.timeStamp-d.at < 85 ? d.speed : 0, d.width);
      if (step) change(index-step);
    }
  }

  const toggle = () => { setSeries(false); expand(!expanded); };
  function toggleSeries() {
    const button = stage.current!.querySelector<HTMLButtonElement>("[data-start]")!;
    if (series === (button.getAttribute("aria-pressed") === "true")) button.click();
    setSeries(!series);
  }

  return <section id="reels" className="kd-arc" data-shape={current.ratio} aria-labelledby="arc-title"
    aria-roledescription={t("Карусель","Carousel")} data-open={expanded || undefined}
    onKeyDown={e => {
      if (e.altKey || e.ctrlKey || e.metaKey || (e.target instanceof HTMLVideoElement)) return;
      if (e.key === "Escape") { expand(false); return; }
      const next = new Map([["ArrowLeft",index-1],["ArrowRight",index+1],["Home",0],["End",n-1]]).get(e.key);
      if (next !== undefined) { e.preventDefault(); change(next); stage.current?.focus({preventScroll:true}); }
    }}>
    <div className="ka-top">
      <small><Clapperboard/>{t("Видеовитрина","Showreel")}</small>
      <h2 id="arc-title">{t("Истории в движении","Stories in motion")}</h2>
      <p>{t("Локальная подборка для вдохновения. Права на публикацию не подтверждены.",
        "Private references for inspiration. Public display rights are unconfirmed.")}</p>
    </div>
    <div className="ka-stage" ref={stage} role="group" tabIndex={0}
      aria-label={t("Выбор ролика стрелками влево и вправо","Choose a clip with the left and right arrows")}
      onPointerDown={begin} onPointerMove={move} onPointerUp={finish} onPointerCancel={finish} onLostPointerCapture={e => {
        // Touch initially belongs to the hit child. Ignore the handoff to the rail.
        if (e.target === e.currentTarget) finish(e);
      }}
      onClickCapture={e => {
        if (suppress.current && e.detail) { e.preventDefault(); e.stopPropagation(); }
        suppress.current = false;
      }}>
      {items.map((r,i) => {
        let step = (i-index+n)%n;
        if (step > n/2) step -= n;
        if (Math.abs(step)>3) return null;
        const style = {"--step":step} as CSSProperties;
        return <div className="ka-slot" key={r.id} style={style} data-center={!step || undefined}>
          {step ? <button className="ka-frame" type="button" tabIndex={-1}
            aria-label={r.title[lang]} onClick={() => {change(i);stage.current?.focus({preventScroll:true});}}>
          <img alt="" loading="lazy" decoding="async" src={r.poster} draggable={false}/>
          <span>{r.title[lang]}</span>
        </button> : <article className="ka-frame" data-reel={r.id} onClick={e => { if (e.target === e.currentTarget) toggle(); }}>
          <video poster={r.poster} data-src={r.preview} muted playsInline preload="none" aria-label={label}
            onEnded={() => {
              if (series && !document.hidden && !quiet && index+1<n) setIndex(index+1);
              else setSeries(false);
            }}
            onError={() => setSeries(false)}/>
          <button type="button" className="ka-play" aria-label={start} data-start={start}
            onClick={() => setSeries(false)} data-pause={t("Пауза","Pause")+" · "+label}>
            <Play/><Pause/><RotateCcw/>
          </button>
          <button type="button" aria-expanded={expanded} className="ka-expand" onClick={toggle}
            aria-label={expanded ? t("Свернуть","Collapse") : t("Раскрыть видео","Expand clip")}>
            {expanded ? <Minimize2/> : <Expand/>}
          </button>
          <span role="status">{t("Видео недоступно. Повторить?","Clip unavailable. Retry?")}</span>
        </article>}</div>;
      })}
    </div>
    <div className="ka-nav">
      <button type="button" onClick={() => change(index-1)} aria-label={t("Предыдущий","Previous")}><ArrowLeft/></button>
      <div aria-live="polite" aria-atomic="true">
        <small>{String(index+1).padStart(2,"0")} / {n} <b>·</b> {current.category[lang]} <b>·</b> {Math.round(current.seconds)} {t("с","s")}</small>
        <h3>{label}</h3>
      </div>
      <button type="button" onClick={() => change(index+1)} aria-label={t("Следующий","Next")}><ArrowRight/></button>
    </div>
    <div className="ka-more">
      {!quiet && <button className="ka-auto" type="button" aria-pressed={series} onClick={toggleSeries}>
        {series ? <Pause/> : <Play/>}{series ? t("Остановить показ","Stop series") : t("Смотреть подряд","Play in sequence")}</button>}
      <a href={"Library-private.html?lang="+lang+"#"+current.id}>{t("В библиотеку","View in library")}<ArrowRight/></a>
    </div>
  </section>;
}
