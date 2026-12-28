import { ArrowDown, ArrowRight, ArrowUpRight, CalendarClock, Captions, Clapperboard, Compass, Cpu, FileText, Film, Layers, Maximize2, Plug, Radio, Users } from "lucide-react";
import { useEffect, useState } from "react";
import { LocalVideoSelection } from "./LocalVideoSelection";
import { KadrDeck } from "../brand/KadrDeck";
import { copy } from "./copy";
import preview from "./review-preview.webp";
import "./landing.css";

const stageIcons = [Users, Compass, FileText, Clapperboard, Captions, Radio];
const toolIcons = [Cpu, Plug, Layers];
const repository = "https://github.com/nugamak/AIContentFactory";

const readLanguage = () => new URLSearchParams(window.location.search).get("lang") === "en" ? "en" : "ru";

export default function Landing() {
  const local = window.self === window.top && ["127.0.0.1", "localhost", "[::1]"].includes(location.hostname);
  const [language, setLanguage] = useState<"ru" | "en">(readLanguage);
  // A full reload would discard the local folder. Preserve normal link behavior elsewhere.
  useEffect(() => {
    if (!local) return;
    const restore = () => setLanguage(readLanguage());
    window.addEventListener("popstate", restore);
    return () => window.removeEventListener("popstate", restore);
  }, [local]);
  const t = copy[language];

  useEffect(() => {
    const previousTitle = document.title;
    const previousLang = document.documentElement.lang;
    document.title = t.title;
    document.documentElement.lang = language;
    return () => {
      document.title = previousTitle;
      document.documentElement.lang = previousLang;
    };
  }, [language, t.title]);

  return (
    <div className="landing" id="top">
      <a className="skip-link" href="#landing-main">{t.skip}</a>
      <header className="landing-header">
        <div className="landing-width landing-header__inner">
          <a className="landing-brand" href="#top">
            <KadrDeck reveal />
          </a>
          <nav aria-label={t.nav} className="landing-nav">
            <a href="#workflow">{t.links.workflow}</a>
            <a href="#tools">{t.links.tools}</a>
            <a href="#faq">{t.links.faq}</a>
          </nav>
          <div className="landing-header__actions">
            <div className="landing-language" role="group" aria-label={t.language}>
              {(["ru", "en"] as const).map((lang) => (
                <a key={lang} href={`/landing?lang=${lang}`} hrefLang={lang} lang={lang}
                  onClick={event => {
                    if (!local || event.button || event.ctrlKey || event.shiftKey || event.altKey || event.metaKey) return;
                    event.preventDefault();
                    if (lang !== language) {
                      history.pushState(null, "", event.currentTarget.href);
                      setLanguage(lang);
                    }
                  }}
                  aria-current={lang === language ? "true" : undefined}>{lang.toUpperCase()}</a>
              ))}
            </div>
            <a className="landing-button landing-button--header" href="/">{t.open}<ArrowUpRight aria-hidden /></a>
          </div>
        </div>
      </header>

      <main id="landing-main" tabIndex={-1}>
        <section className="landing-width landing-hero" aria-labelledby="landing-title">
          <div className="landing-hero__copy">
            <p className="landing-label"><span aria-hidden />{t.hero.label}</p>
            <h1 id="landing-title">{t.hero.first}<br /><span>{t.hero.second}</span></h1>
            <p className="landing-lede">{t.hero.description}</p>
            <div className="landing-actions">
              <a className="landing-button landing-button--primary" href="/">{t.open}<ArrowUpRight aria-hidden /></a>
              <a className="landing-button landing-button--quiet" href="#workflow">{t.explore}<ArrowDown aria-hidden /></a>
            </div>
          </div>
          <figure className="landing-preview">
            <div className="landing-preview__bar"><Film aria-hidden />{t.hero.preview}<span>REVIEW</span></div>
            <img src={preview} width={1100} height={940} alt={t.hero.alt} fetchPriority="high" />
            <figcaption>
              <span>{t.hero.sample}</span>
              <a href={preview}><Maximize2 aria-hidden />{t.hero.enlarge}</a>
            </figcaption>
          </figure>
        </section>

        {local && <LocalVideoSelection lang={language}/>}

        <section className="landing-section" id="workflow" aria-labelledby="workflow-title">
          <div className="landing-width">
            <div className="landing-section__heading">
              <h2 id="workflow-title">{t.workflow.title}</h2><p>{t.workflow.description}</p>
            </div>
            <ol className="landing-workflow">
              {t.workflow.steps.map(([title, description], index) => {
                const Icon = stageIcons[index]!;
                return <li key={title}><Icon aria-hidden /><h3>{title}</h3><p>{description}</p></li>;
              })}
            </ol>
            <aside className="landing-daily" aria-labelledby="landing-daily-title">
              <CalendarClock aria-hidden />
              <div><h3 id="landing-daily-title">{t.workflow.daily.title}</h3><p>{t.workflow.daily.description}</p></div>
            </aside>
          </div>
        </section>

        <section className="landing-section landing-section--tools" id="tools" aria-labelledby="tools-title">
          <div className="landing-width">
            <div className="landing-section__heading">
              <h2 id="tools-title">{t.tools.title}</h2><p>{t.tools.description}</p>
            </div>
            <div className="landing-tool-grid">
              {t.tools.cards.map(({ title, label, body }, index) => {
                const Icon = toolIcons[index]!;
                return <article key={title}><Icon aria-hidden /><h3>{title}</h3>
                  <p className="landing-tool-status">{label}</p><p>{body}</p></article>;
              })}
            </div>
            <aside className="landing-hardware" aria-labelledby="hardware-title">
              <h3 id="hardware-title">{t.tools.hardware}</h3>
              <div><p>{t.tools.requirements}</p><p>{t.tools.measured}</p></div>
            </aside>
          </div>
        </section>

        <section className="landing-width landing-section landing-faq" id="faq" aria-labelledby="faq-title">
          <h2 id="faq-title">{t.faq.title}</h2>
          <div>{t.faq.items.map(([question, answer]) => (
            <details key={question}><summary>{question}</summary><p>{answer}</p></details>
          ))}</div>
        </section>

        <section className="landing-width landing-final" aria-labelledby="final-title">
          <div><h2 id="final-title">{t.final.title}</h2><p>{t.final.description}</p></div>
          <a className="landing-button landing-button--primary" href="/">{t.open}<ArrowRight aria-hidden /></a>
        </section>
      </main>
      <footer className="landing-width landing-footer">
        <KadrDeck /><a href={repository}>{t.footer.docs}<ArrowUpRight aria-hidden /></a><a href="#top">{t.footer.top}</a>
      </footer>
    </div>
  );
}
