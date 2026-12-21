import { useEffect, useRef, useState } from "react";
import { Pause, Play, RotateCcw, ArrowUpRight } from "lucide-react";
import { link, showcase, type Reel } from "../creative/reels";
import "./reel-wall.css";

export function watchReels(root: HTMLElement, automatic: boolean, onBlocked?: () => void, settleMs = 0) {
  const tiles = Array.from(root.querySelectorAll<HTMLElement>("[data-reel]"));
  const slots = tiles.map(tile => ({
    tile, video: tile.querySelector("video")!, button: tile.querySelector("button")!,
    ratio: 0, manual: false, stopped: false, failed: false, pending: false, ticket: 0,
  }));
  type Slot = typeof slots[number];
  const reduce = matchMedia("(prefers-reduced-motion: reduce), (max-width: 700px)");
  const nav = navigator as Navigator & {connection?: {saveData?: boolean}; deviceMemory?: number};
  const calm = () => reduce.matches || !!nav.connection?.saveData ||
    (nav.deviceMemory ?? 8) <= 4 || (nav.hardwareConcurrency || 8) <= 4;
  // Let a moving card settle on its poster. Manual play keeps the user gesture.
  let settled = !settleMs;
  const timer = settled ? undefined : window.setTimeout(() => { settled = true; sync(); }, settleMs);
  const controller = new AbortController();
  const options = {signal: controller.signal};
  function mark(s: Slot, state: string) {
    s.tile.dataset.state = state;
    const active = state === "playing";
    s.button.setAttribute("aria-label", (active ? s.button.dataset.pause : s.button.dataset.start)!);
    s.button.setAttribute("aria-pressed", String(active));
  }
  function stop(s: Slot) {
    ++s.ticket;
    s.pending = false;
    s.video.pause();
    mark(s, s.failed ? "error" : "paused");
  }
  function start(s: Slot) {
    if (s.pending || !s.video.paused) return;
    const v = s.video, ticket = ++s.ticket;
    s.pending = true;
    if (!v.hasAttribute("src")) v.src = v.dataset.src!;
    v.muted = true;
    void v.play().then(() => {
      if (s.ticket === ticket) { s.pending = false; mark(s,"playing"); }
    }, (error: unknown) => {
      if (s.ticket !== ticket) return;
      // A refused automatic start is still a playable poster.
      s.stopped = true;
      s.failed = !(error instanceof DOMException && error.name === "NotAllowedError");
      onBlocked?.();
      stop(s);
    });
  }
  function sync() {
    const quiet = document.hidden || calm();
    root.toggleAttribute("data-quiet", quiet);
    const visible = slots.filter(s => !document.hidden && s.ratio >= .32 && !s.stopped &&
      (s.manual || (settled && automatic && !quiet && s.ratio >= .55)));
    const chosen = visible.sort((a,b) => Number(b.manual) - Number(a.manual) || b.ratio - a.ratio)
      .slice(0, 1);
    for (const s of slots) {
      if (!chosen.includes(s) && (s.pending || !s.video.paused)) stop(s);
      if (s.ratio < .32 || document.hidden) s.manual = false;
    }
    chosen.forEach(start);
  }
  const posters = new IntersectionObserver(entries => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      const video = entry.target as HTMLVideoElement;
      if (video.dataset.poster) video.poster = video.dataset.poster;
      posters.unobserve(video);
    }
  }, {rootMargin: "360px 0px"});
  const observer = new IntersectionObserver(entries => {
    for (const e of entries) {
      const slot = slots.find(s => s.video === e.target)!;
      slot.ratio = e.intersectionRatio;
      if (e.isIntersecting) {
        slot.tile.classList.add("kw-seen");
        root.classList.add("kw-enter");
      }
    }
    sync();
  }, {threshold:[0,.32,.55,.8,1]});
  for (const s of slots) {
    posters.observe(s.video);
    observer.observe(s.video);
    s.video.addEventListener("ended", () => {
      s.stopped = true;
      s.manual = false;
      mark(s, "ended");
    }, options);
    s.video.addEventListener("error", () => { s.failed = s.stopped = true; stop(s); sync(); }, options);
    s.button.addEventListener("click", () => {
      if (s.pending || !s.video.paused) {
        s.manual = false;
        s.stopped = true;
      } else {
        for (const slot of slots) slot.manual = false;
        if (s.failed) s.video.removeAttribute("src");
        s.manual = true;
        s.failed = s.stopped = false;
        // A click can arrive during an anchor jump, before IntersectionObserver updates.
        const rect = s.video.getBoundingClientRect();
        if (rect.top < 0 || rect.bottom > innerHeight || s.ratio < .32) {
          s.video.scrollIntoView({block:"center",behavior:"instant"});
          const current = s.video.getBoundingClientRect();
          s.ratio = Math.max(0, Math.min(innerHeight,current.bottom) - Math.max(0,current.top)) /
            Math.max(1,current.height);
        }
      }
      sync();
    }, options);
  }
  document.addEventListener("visibilitychange", sync, options);
  reduce.addEventListener("change", sync, options);
  window.addEventListener("pagehide", () => slots.forEach(stop), options);
  window.addEventListener("pageshow", sync, options);
  return () => {
    clearTimeout(timer);
    posters.disconnect();
    observer.disconnect();
    controller.abort();
    for (const s of slots) { stop(s); s.video.removeAttribute("src"); s.video.load(); }
  };
}

export function ReelWall({ items, lang, localReview = false }: {
  items: Reel[];
  lang: "ru" | "en";
  localReview?: boolean;
}) {
  const root = useRef<HTMLElement>(null);
  const [auto, setAuto] = useState(true);
  const [manualOnly, setManualOnly] = useState(true);
  useEffect(() => {
    const mq = matchMedia("(prefers-reduced-motion: reduce), (max-width: 700px)");
    const update = () => {
      const nav = navigator as Navigator & {connection?: {saveData?: boolean}; deviceMemory?: number};
      setManualOnly(mq.matches || !!nav.connection?.saveData || (nav.deviceMemory ?? 8) <= 4 ||
        (nav.hardwareConcurrency || 8) <= 4);
    };
    update();
    mq.addEventListener("change", update);
    return () => mq.removeEventListener("change", update);
  }, []);
  const cards = showcase(items, localReview ? "local-review" : "landing");
  const ru = lang === "ru";
  useEffect(() => {
    if (root.current) return watchReels(root.current, auto);
  }, [auto, items, lang, localReview]);
  if (!cards.length) return null;
  return <section className="kd-wall" ref={root} id="reels" aria-labelledby="reel-title">
    <div className="kw-header">
      <div><small>KadrDeck &nbsp; / &nbsp; {ru ? "Киноколлекция" : "Film collection"}</small>
        <h2 id="reel-title">{ru ? "Приёмы в движении" : "Motion studies"}</h2>
        <p>{ru ? "Лицензированные примеры для вдохновения. Автор и условия указаны у каждого ролика." :
          "Licensed films for inspiration. Each study includes its source and terms."}</p></div>
      {manualOnly ? <small>{ru ? "Запуск по нажатию" : "Tap to play"}</small> :
      <button type="button" className="kw-toggle" aria-pressed={auto} onClick={() => setAuto(!auto)}>
        {auto ? <Pause/> : <Play/>}{ru ? (auto ? "Только вручную" : "Разрешить автовоспроизведение") :
          (auto ? "Manual playback" : "Allow autoplay")}</button>}
    </div>
    <div className="kw-grid">{cards.map((r,i) => {
      const title = r.title[lang];
      const start = (ru ? "Воспроизвести · " : "Play · ") + title;
      return <article data-reel={r.id} key={r.id} className={"kw-" + r.ratio}>
        <div className="kw-stage">
          <video data-poster={r.poster} data-src={r.preview} muted loop playsInline preload="none" aria-label={title} />
          <span className="kw-index">{String(i+1).padStart(2,"0")} / {r.category[lang]}</span>
          <div className="kw-caption"><h3>{title}</h3>
            <span>{r.origin === "KADRDECK_GENERATED" ? "KadrDeck" : r.author} · {Math.ceil(r.seconds)} {ru ? "с" : "s"}</span>
          </div>
          <button type="button" aria-label={start} data-start={start}
            data-pause={(ru ? "Пауза · " : "Pause · ") + title}><Play/><Pause/><RotateCcw/></button>
          <span role="status">{ru ? "Видео недоступно" : "Video unavailable"}</span>
        </div>
        <div className="kw-by"><a href={link(r.source)} target="_blank" rel="noopener noreferrer">{r.author} <ArrowUpRight/></a>
          <a href={link(r.license)} target="_blank" rel="noopener noreferrer">{r.evidence}</a>
          <span>{ru ? "Фрагмент и постер · без звука" : "Silent excerpt and still"}</span></div>
      </article>;
    })}</div>
  </section>;
}
