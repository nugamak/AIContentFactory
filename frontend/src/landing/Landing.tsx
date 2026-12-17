import {
  ArrowDown, ArrowUp, ArrowUpRight, CalendarClock, Captions, Cpu, Film, ListVideo,
  Menu, MonitorCheck, Play, Plug, Plus, Scissors, ShieldCheck, X,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { approved, review } from "./catalog";
import { copy, type Copy, type Language } from "./copy";
import { Background, Gallery, Lightbox, type Detail, type Inspect } from "./Media";
import { Signal } from "./Signal";
import { PathArt, Workflow } from "./Workflow";
import "@fontsource-variable/jetbrains-mono";
import "./landing.css";

const repository = "https://github.com/nugamak/AIContentFactory";
const icons = [CalendarClock, Scissors, Captions, ShieldCheck, ListVideo];
const controls = [Cpu, Plug, MonitorCheck];

function Brand() {
  return <a className="ms-brand" href="#top">
    <span className="factory-mark"><Film aria-hidden /></span>
    <span>AI Content <strong>Factory</strong></span>
  </a>;
}

function OpenStudio({ t }: { t: Copy }) {
  return <a className="ms-btn ms-primary" href="/">{t.open}<ArrowUpRight aria-hidden /></a>;
}

function Header({ lang }: { lang: Language }) {
  const t = copy[lang];
  const [expanded, setExpanded] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);

  return <header className="ms-header"
    onKeyDown={event => {
      if (event.key === "Escape" && expanded) {
        setExpanded(false);
        trigger.current?.focus();
      }
    }}
    onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) setExpanded(false); }}
    onClick={event => { if ((event.target as Element).closest("a")) setExpanded(false); }}>
    <div className="ms-wrap ms-bar">
      <Brand />
      <button ref={trigger} type="button" className="ms-menu ms-icon" aria-expanded={expanded}
        aria-controls="sections" aria-label={expanded ? t.close : t.menu} onClick={() => setExpanded(!expanded)}>
        {expanded ? <X aria-hidden /> : <Menu aria-hidden />}
      </button>
      <nav id="sections" aria-label={t.nav} data-open={expanded}>
        {Object.entries(t.links).map(([id, name]) => <a key={id} href={`#${id}`}>{name}</a>)}
        <OpenStudio t={t} />
      </nav>
      <div className="ms-languages" role="group" aria-label={t.language}>
        {(["ru", "en"] as const).map(key =>
          <a key={key} href={`/landing?lang=${key}`} hrefLang={key} lang={key}
            aria-current={lang === key ? "true" : undefined}>{key.toUpperCase()}</a>)}
      </div>
      <OpenStudio t={t} />
    </div>
  </header>;
}

function Hero({ lang, inspect }: { lang: Language; inspect: Inspect }) {
  const t = copy[lang];
  const demo = approved.demo;
  return <section className="ms-hero" aria-labelledby="landing-title">
    <div className="ms-wrap ms-intro">
      <div className="ms-lead">
        <p className="ms-label ms-kicker">{t.hero.label}</p>
        <h1 id="landing-title">{t.hero.first} <span>{t.hero.middle} <em>{t.hero.end}</em></span></h1>
        <p className="ms-description">{t.hero.description}</p>
        <div className="ms-actions">
          <OpenStudio t={t} />
          {demo
            ? <button className="ms-btn" type="button" onClick={() => inspect(demo)} aria-haspopup="dialog">
              {t.demo}<Play aria-hidden />
            </button>
            : <a className="ms-btn" href="#workflow">{t.workflow.title}<ArrowDown aria-hidden /></a>}
        </div>
      </div>
      <Background asset={approved.hero} lang={lang}><Signal text={t.hero} /></Background>
    </div>
    <div className="ms-wrap ms-rail">
      <a href="#paths" className="ms-scroll"><ArrowDown aria-hidden size={16} />{t.hero.scroll}</a>
      <span className="ms-ticks" aria-hidden />
      <button className="ms-peek" type="button" onClick={() => inspect(review)} aria-haspopup="dialog">
        <span className="ms-portrait" />
        <span><small>{t.hero.look}</small>{t.hero.peek}</span>
        <ArrowUpRight aria-hidden size={18} />
      </button>
    </div>
  </section>;
}

function Features({ t }: { t: Copy }) {
  return <section id="tools" className="ms-wrap ms-block" aria-labelledby="tools-title">
    <h2 id="tools-title">{t.features.title}</h2>
    <div className="ms-tools">
      {t.features.cards.map(([name, status, body], i) => {
        const Icon = icons[i] ?? Film;
        return <article key={name}>
          <div className="ms-label"><Icon aria-hidden />{status}</div>
          {i < 2 && <PathArt source={!!i} />}
          <h3>{name}</h3>
          <p>{body}</p>
        </article>;
      })}
    </div>
  </section>;
}

function About({ t }: { t: Copy }) {
  return <>
    <section className="ms-wrap ms-block ms-split" aria-labelledby="control-title">
      <h2 id="control-title">{t.control.title}</h2>
      <div className="ms-stack">
        {t.control.parts.map(([title, body], i) => {
          const Icon = controls[i] ?? MonitorCheck;
          return <article key={title}>
            <Icon aria-hidden size={30} />
            <h3>{title}</h3><p>{body}</p>
          </article>;
        })}
      </div>
    </section>
    <section className="ms-wrap ms-block ms-split" id="faq" aria-labelledby="faq-title">
      <div><p className="ms-label ms-kicker">FAQ</p><h2 id="faq-title">{t.faq.title}</h2></div>
      <div>{t.faq.items.map(([question, answer]) => (
        <details key={question}>
          <summary>{question}<Plus aria-hidden size={20} /></summary>
          <p>{answer}</p>
        </details>
      ))}</div>
    </section>
    <section className="ms-final" aria-labelledby="final-title">
      <div className="ms-wrap">
        <h2 id="final-title">{t.final.title}</h2>
        <p>{t.final.description}</p>
        <OpenStudio t={t} />
      </div>
    </section>
  </>;
}

export default function Landing() {
  const lang = new URLSearchParams(location.search).get("lang") === "en" ? "en" : "ru";
  const t = copy[lang];
  const [detail, inspect] = useState<Detail | null>(null);

  useEffect(() => {
    const title = document.title;
    const language = document.documentElement.lang;
    document.title = t.title;
    document.documentElement.lang = lang;
    return () => {
      document.title = title;
      document.documentElement.lang = language;
    };
  }, [lang, t]);

  return <div id="top" className="molten">
    <meta name="description" content={t.hero.description} />
    <a className="skip-link" href="#landing-main">{t.skip}</a>
    <Header lang={lang} />
    <main id="landing-main" tabIndex={-1}>
      <Hero lang={lang} inspect={inspect} />
      <Workflow lang={lang} inspect={inspect} />
      <Features t={t} />
      <Gallery lang={lang} inspect={inspect} />
      <About t={t} />
    </main>
    <footer className="ms-wrap ms-footer">
      <Brand />
      <a href={repository}>GitHub <ArrowUpRight aria-hidden size={16} /></a>
      <a href={`${repository}/blob/main/README.md`}>{t.footer.docs}<ArrowUpRight aria-hidden size={16} /></a>
      <a href="#top">{t.footer.top}<ArrowUp aria-hidden size={16} /></a>
    </footer>
    {detail && <Lightbox asset={detail} lang={lang} dismiss={() => inspect(null)} />}
  </div>;
}
