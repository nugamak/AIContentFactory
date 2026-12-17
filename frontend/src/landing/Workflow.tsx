import { ArrowRight, Check, Maximize2 } from "lucide-react";
import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { copy, type Language } from "./copy";
import { Background, type Inspect } from "./Media";
import { approved, review } from "./catalog";

const wave = Array.from({ length: 68 }, (_, i) => {
  const size = 6 + 45 * Math.abs(Math.sin(i * .21) * Math.sin(i * 3.78));
  return `M${i * 3} ${64 - size}v${size * 2}`;
}).join("");

export function PathArt({ source }: { source: boolean }) {
  return <svg className="ms-path-art" viewBox="0 0 204 128" fill="none" stroke="currentColor" aria-hidden>
    {source ? <>
      <path d={wave} opacity=".35" strokeWidth="1.5" />
      <path d={wave} strokeWidth="1.5" clipPath="inset(0 26% 0 28%)" />
      <path d="M66 6h-9v116h9M142 6h9v116h-9" strokeWidth="2" />
    </> : Array.from({ length: 13 }, (_, i) =>
      <rect key={i} x={i * 11 + 4} y={16} width="56" height="96" rx="4" opacity={(i + 1) / 13}
        transform={`rotate(${(i - 7) * 2} ${i * 11 + 32} 64)`} />)}
  </svg>;
}

function Story({ lang, source, inspect }: { lang: Language; source: boolean; inspect: Inspect }) {
  const t = copy[lang].workflow;
  const [active, setActive] = useState(0);
  const steps = useRef<HTMLOListElement>(null);

  // Follow the step nearest the reading line only while the list is on screen.
  // Manual selection also works without scroll animation or IntersectionObserver.
  useEffect(() => {
    const list = steps.current!;
    const reduced = matchMedia("(prefers-reduced-motion: reduce)");
    if (!("IntersectionObserver" in window)) return;
    let pending = 0;
    const select = () => {
      pending = 0;
      const line = window.innerHeight * (window.innerWidth < 800 ? .65 : .52);
      const positions = Array.from(list.children, item => item.getBoundingClientRect());
      const distances = positions.map(box => Math.abs(box.top + box.height / 2 - line));
      setActive(distances.indexOf(Math.min(...distances)));
    };
    const sync = () => {
      if (!pending && !reduced.matches && !document.hidden) pending = requestAnimationFrame(select);
    };
    const stop = () => {
      window.removeEventListener("scroll", sync);
      cancelAnimationFrame(pending);
      pending = 0;
    };
    const observer = new IntersectionObserver(([entry]) => {
      if (entry?.isIntersecting) {
        window.addEventListener("scroll", sync, { passive: true });
        sync();
      } else stop();
    });
    observer.observe(list);
    return () => { observer.disconnect(); stop(); };
  }, []);

  const label = source && active < 2 ? t.source[active] : t.labels[active];
  return <section id="workflow" className="ms-wrap ms-block" aria-labelledby="process-title">
    <h2 id="process-title">{t.title}</h2>
    <div className="ms-process">
      <ol ref={steps}>
        {t.stages.map((step, index) => <li key={step}>
          <button type="button" aria-pressed={active === index} aria-controls="ms-stage"
            onClick={() => setActive(index)}>
            <span className="ms-no" aria-hidden>0{index + 1}</span>
            <strong>{step}</strong>
            <span>{(source ? t.shorts : t.original)[index]}</span>
          </button>
        </li>)}
      </ol>
      <div id="ms-stage" className="ms-stage">
        <div className="ms-frame">
          <Background lang={lang} asset={approved.stages?.[active] ?? approved.pipeline}>
            <div className="ms-frame-content" key={active} data-step={active}>
              {active === 0 && <>
                <span className="ms-portrait" />
                <p>{source ? t.recording : t.idea}</p>
              </>}
              {active === 1 && <PathArt source={source} />}
              {active === 2 && <div className="ms-transcript" />}
              {active === 3 && <button type="button" onClick={() => inspect(review)} aria-haspopup="dialog"
                aria-label={t.detail}>
                <img alt={review.alt[lang]} src={review.path} />
                <span className="ms-icon"><Maximize2 aria-hidden /></span>
              </button>}
            </div>
          </Background>
        </div>
        <div className="ms-stage-label">
          <span>0{active + 1} / 04</span>
          <strong>{label}</strong>
          <span className="ms-meter" aria-hidden>{t.stages.map((name, i) => <i key={name} data-lit={i <= active} />)}</span>
        </div>
      </div>
    </div>
  </section>;
}

export function Workflow({ lang, inspect }: { lang: Language; inspect: Inspect }) {
  const [mode, setMode] = useState(0);
  const tabs = useRef<HTMLDivElement>(null);
  const t = copy[lang].paths;

  function navigate(event: KeyboardEvent) {
    const keys: Record<string, number> = { Home: 0, End: 1, ArrowLeft: 1 - mode, ArrowRight: 1 - mode };
    if (matchMedia("(max-width: 599px)").matches) {
      keys.ArrowUp = keys.ArrowDown = 1 - mode;
    }
    if (!Object.hasOwn(keys, event.key)) return;
    event.preventDefault();
    const next = keys[event.key]!;
    setMode(next);
    tabs.current?.querySelectorAll("button")[next]?.focus();
  }

  return <>
    <section className="ms-wrap ms-block" id="paths" aria-labelledby="paths-title">
      <h2 id="paths-title">{t.title}</h2>
      <div className="ms-choices" ref={tabs} role="tablist" aria-labelledby="paths-title" onKeyDown={navigate}>
        {t.choices.map(({ title, tag }, i) => <button key={tag} type="button" role="tab"
          id={`choice-${i}`} aria-controls={`path-${i}`} aria-selected={mode === i} tabIndex={mode === i ? 0 : -1}
          onClick={() => setMode(i)}>
          <span className="ms-label">{tag}</span>
          <strong>{title}</strong>
          <span className="ms-select">{mode === i && <Check size={16} aria-hidden />}</span>
          <PathArt source={!!i} />
        </button>)}
      </div>
      {t.choices.map(({ tag, intro, route }, i) => <div key={tag} className="ms-explain" role="tabpanel"
        id={`path-${i}`} aria-labelledby={`choice-${i}`} hidden={i !== mode} tabIndex={0}>
        <p>{intro}</p>
        <ol>{route.map((part, j) => <li key={part}>
          {j > 0 && <ArrowRight size={16} aria-hidden />}{part}
        </li>)}</ol>
      </div>)}
    </section>
    <Story key={mode} lang={lang} source={!!mode} inspect={inspect} />
  </>;
}
