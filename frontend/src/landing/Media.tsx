import { Maximize2, Pause, Play, X } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { copy, type Language } from "./copy";
import { approved, review, type Backdrop, type Example } from "./catalog";

type Connection = EventTarget & { saveData?: boolean; effectiveType?: string };

function useStaticMedia() {
  const [still, setStill] = useState(true);
  useEffect(() => {
    const preference = matchMedia("(prefers-reduced-motion: reduce)");
    const connection = (navigator as Navigator & { connection?: Connection }).connection;
    const update = () => setStill(!("IntersectionObserver" in window) || preference.matches || !!connection?.saveData ||
      !!connection?.effectiveType?.endsWith("2g") || navigator.hardwareConcurrency <= 2);
    update();
    preference.addEventListener("change", update);
    connection?.addEventListener("change", update);
    return () => {
      preference.removeEventListener("change", update);
      connection?.removeEventListener("change", update);
    };
  }, []);
  return still;
}

export function Background({ asset, lang, children }: { asset?: Backdrop; lang: Language; children: ReactNode }) {
  if (!asset) return children;
  return <Ambient key={asset.poster} asset={asset} lang={lang}>{children}</Ambient>;
}

// The approved poster stays under the muted video until it actually plays.
function Ambient({ asset, lang, children }: { asset: Backdrop; lang: Language; children: ReactNode }) {
  const host = useRef<HTMLDivElement>(null);
  const player = useRef<HTMLVideoElement>(null);
  const still = useStaticMedia();
  const [mobile, setMobile] = useState(() => matchMedia("(max-width: 799px)").matches);
  const footage = mobile && asset.mobile ? asset.mobile : asset;
  const [failed, setFailed] = useState(false);
  const [paused, setPaused] = useState(false);
  const [visible, setVisible] = useState(false);
  const [loaded, setLoaded] = useState<string>();
  const playing = !!footage.video && !failed && !still;

  useEffect(() => {
    if (!asset.mobile) return;
    const narrow = matchMedia("(max-width: 799px)");
    const update = () => {
      setMobile(narrow.matches);
      setFailed(false);
    };
    narrow.addEventListener("change", update);
    return () => narrow.removeEventListener("change", update);
  }, [asset.mobile]);

  useEffect(() => {
    const element = host.current;
    if (!playing || !element) return;
    let onscreen = false;
    const sync = () => setVisible(onscreen && !document.hidden);
    const observer = new IntersectionObserver(([entry]) => {
      onscreen = !!entry?.isIntersecting;
      sync();
    });
    observer.observe(element);
    document.addEventListener("visibilitychange", sync);
    return () => {
      observer.disconnect();
      document.removeEventListener("visibilitychange", sync);
    };
  }, [playing]);

  useEffect(() => {
    const video = player.current;
    if (!video) return;
    if (!visible || paused || !playing) {
      video.pause();
      return;
    }
    let ignore = false;
    video.play().catch(() => { if (!ignore) setPaused(true); });
    return () => { ignore = true; };
  }, [visible, paused, playing, footage.video]);

  if (failed) return children;
  return <div ref={host} className="ms-background">
    <img alt="" src={footage.poster} onError={() => setFailed(true)} />
    {playing && <>
      <video ref={player} src={footage.video} preload="none" loop muted playsInline aria-hidden
        data-ready={loaded === footage.video} onPlaying={() => setLoaded(footage.video)} onError={() => setFailed(true)} />
      <button className="ms-icon" type="button" onClick={() => setPaused(!paused)}
        aria-label={paused ? copy[lang].resume : copy[lang].pause}>
        {paused ? <Play aria-hidden /> : <Pause aria-hidden />}
      </button>
    </>}
  </div>;
}

export type Detail = Example | typeof review;
export type Inspect = (asset: Detail) => void;

export function Lightbox({ asset, lang, dismiss }: { asset: Detail; lang: Language; dismiss: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [error, setError] = useState(false);
  const t = copy[lang];
  useEffect(() => {
    const element = dialog.current!;
    const previous = document.activeElement;
    element.showModal();
    return () => {
      element.close();
      if (previous instanceof HTMLElement) previous.focus({ preventScroll: true });
    };
  }, []);

  return <dialog className="ms-dialog" ref={dialog} aria-labelledby="gallery-title"
    onCancel={dismiss} onClick={e => { if (e.target === e.currentTarget) dismiss(); }}>
    <div>
      <header>
        <h3 id="gallery-title">{asset.type === "image" ? t.gallery.heading : asset.caption[lang]}</h3>
        <button type="button" className="ms-icon" onClick={dismiss} aria-label={t.close}><X aria-hidden /></button>
      </header>
      {asset.type === "image" ? <>
        <img src={asset.path} alt={asset.alt[lang]} />
        <p>{asset.caption[lang]} <a href={asset.path}>{t.gallery.enlarge}</a></p>
      </> : error ? <p role="status">{t.unavailable}</p> :
        <video controls playsInline preload="metadata" poster={asset.poster} src={asset.video}
          aria-label={asset.alt[lang]} onError={() => setError(true)}>
          {(["ru", "en"] as const).map(key => <track key={key} kind="captions" src={asset.tracks[key]}
            srcLang={key} label={key.toUpperCase()} default={key === lang} />)}
        </video>}
    </div>
  </dialog>;
}

export function Gallery({ lang, inspect }: { lang: Language; inspect: Inspect }) {
  const t = copy[lang].gallery;
  return <section id="examples" className="ms-wrap ms-block" aria-labelledby="examples-title">
    <h2 id="examples-title">{t.title}</h2>
    <figure className="ms-gallery">
      <button type="button" className="ms-shot" onClick={() => inspect(review)} aria-haspopup="dialog"
        aria-label={copy[lang].workflow.detail}>
        <img src={review.path} width="1100" height="940" alt={review.alt[lang]} decoding="async" />
        <span className="ms-icon"><Maximize2 aria-hidden /></span>
      </button>
      <figcaption>
        {!approved.gallery.length && <span className="ms-label">{t.label}</span>}
        <h3>{t.heading}</h3>
        <p>{t.body}</p>
        <p>{review.caption[lang]}</p>
        <a className="ms-link" href={review.path}>{t.enlarge} <Maximize2 aria-hidden size={16} /></a>
      </figcaption>
    </figure>
    {approved.gallery.length > 0 && <div className="ms-reel">
      {approved.gallery.map(item => <button key={item.video} type="button" onClick={() => inspect(item)} aria-haspopup="dialog">
        <img src={item.poster} alt={item.alt[lang]} loading="lazy" />
        <span className="ms-label">{t.made}</span>
        <strong><Play size={16} aria-hidden /> {item.caption[lang]}</strong>
        <small>{item.origin}</small>
      </button>)}
    </div>}
  </section>;
}
