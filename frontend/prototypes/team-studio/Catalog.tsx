import { useState } from "react";
import {
  ArrowUpRight,
  AudioLines,
  Boxes,
  Clapperboard,
  Film,
  History,
  Images,
  LayoutGrid,
  ListVideo,
  Mic,
  Plus,
  Radio,
  ScanEye,
  Scissors,
  Search,
  Send,
  SlidersHorizontal,
  Sparkles,
  UserRound,
  UsersRound,
  Workflow,
} from "lucide-react";
import { Poster } from "../../src/workflow/Posters";
import { recipes, recipeTitle, visible, crew, type Recipe, type Id, type Text } from "./graph";
import { useStudio } from "./context";
import { pathFor } from "./data";
export function guide(k: Recipe, t: Text) {
  return {
    team: t("10 ролей от темы до Review", "10 roles from brief to Review"),
    story: t("Тема → три сцены → монтаж", "Brief → three shots → edit"),
    shorts: t("Запись с правами и субтитры", "Cleared recording and captions"),
    product: t("Описание и снимки экрана", "Description and screenshots"),
    voice: t("Свой текст и видеоряд", "Your script and footage"),
    avatar: t("Образ и голос с согласия", "Consented likeness and voice"),
    recut: t("Фрагменты из длинного видео", "Find clips in a longer recording"),
    render: t("Внешний рендер и импорт MP4", "External render and MP4 import"),
    publish: t("Только черновик после Review", "Draft only after Review"),
  }[k];
}
const glyphs = {
  story: Clapperboard,
  product: Images,
  shorts: Scissors,
  recut: Film,
  voice: Mic,
  team: UsersRound,
  render: Boxes,
  publish: Radio,
  avatar: UserRound,
};
const sets: Recipe[] = ["story", "shorts", "product", "team"];
export function Home() {
  const { t, ask, start, failed, show, flow, board, s, a, openExisting } = useStudio();
  const [input, type] = useState(""),
    [expanded, expand] = useState(false);
  const saved = Boolean(flow.draft.brief || flow.draft.recipe || flow.versions.length || s.items.length > 1);
  return (
    <div className="launchpad">
      <section className="welcome">
        <div className="lead">
          <div className="signature">
            <Sparkles />
            FACTORY AI <em>DEMO</em>
          </div>
          <h1>{t("Что будем создавать?", "What will you create?")}</h1>
          <p>
            {t(
              "Выберите шаблон или опишите идею. Сначала вы увидите план.",
              "Choose a template or describe an idea. Review a plan first.",
            )}
          </p>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              ask(input.trim());
            }}
          >
            <input
              aria-label={t("Задача для Copilot", "Brief for Copilot")}
              value={input}
              onChange={(e) => type(e.target.value)}
              maxLength={700}
              placeholder={t("Например, ежедневные Shorts про автомобили", "Try daily Shorts about cars")}
            />
            <button className="action" aria-label="Factory AI Copilot">
              <Send />
            </button>
          </form>
          <small>
            {t("Локальная демонстрация · без запросов к моделям", "Local simulation · no model requests")}
          </small>
        </div>
        <div className="stripArt" aria-hidden>
          <div className="reel rear">
            <Poster kind="render" />
          </div>
          <div className="reel front">
            <Poster kind="story" />
          </div>
          <i>
            01 <b /> 02 <b /> 03
          </i>
        </div>
      </section>
      <div className="catalogTitle">
        <h2>{t("Быстрый старт", "Quick start")}</h2>
        <button aria-expanded={expanded} onClick={() => expand(!expanded)}>
          <LayoutGrid />
          {expanded
            ? t("Свернуть", "Show fewer")
            : t("Все шаблоны", "All templates") + " · " + recipes.length}
        </button>
      </div>
      <div className="recipeGrid">
        {(expanded ? [...sets, ...recipes.filter((k) => !sets.includes(k))] : sets).map((k) => {
          const Icon = glyphs[k];
          return (
            <button
              key={k}
              className={"recipe " + k}
              disabled={failed}
              data-template={k}
              onClick={() => start(k)}
            >
              <span className="artwork">
                {k === "product" ? (
                  <span className="screenScene">
                    <span />
                    <span />
                    <span />
                  </span>
                ) : k === "team" ? (
                  <span className="crewScene">
                    {[UsersRound, Mic, ScanEye, Film].map((I, i) => (
                      <i key={i}>
                        <I />
                      </i>
                    ))}
                  </span>
                ) : (
                  <Poster
                    kind={k === "shorts" || k === "recut" ? "cut" : k === "render" ? "render" : "story"}
                  />
                )}
                <i>
                  <Icon />
                </i>
              </span>
              <span>
                <b>{recipeTitle(k, t)}</b>
                <small>{guide(k, t)}</small>
              </span>
              <ArrowUpRight />
            </button>
          );
        })}
      </div>
      <div className="quickLinks">
        <button onClick={() => openExisting("blank")} disabled={failed}>
          <Plus />
          {t("Свой Workflow", "Custom workflow")}
        </button>
        <button onClick={() => show("models")}>
          <SlidersHorizontal />
          {t("Каталог моделей", "Model catalog")}
        </button>
        <button onClick={() => show("home")}>
          <History />
          {t("Мои процессы", "My workflows")}
        </button>
        <button onClick={() => show("videos")}>
          <ListVideo />
          {t("Мои видео", "My videos")}
        </button>
      </div>
      {saved && (
        <button className="resume" onClick={() => board()}>
          <Workflow />
          <span>
            <small>
              {t("Продолжить", "Resume")} · {a.name}
            </small>
            <b>{flow.draft.name}</b>
          </span>
          <small>
            {visible(flow.draft).length} {t("узлов", "nodes")} · v{flow.versions.length}
          </small>
          <ArrowUpRight />
        </button>
      )}
    </div>
  );
}
export function Gallery() {
  const { t, f, a, online, edit, flow } = useStudio(),
    [q, search] = useState("");
  const all = crew(t),
    members = visible(flow.draft);
  const cards: [string, Id, string, string][] = [
    ["Qwen", "script", "TXT · 3 × 5 s", "story"],
    ["Gemini", "art", "API · " + t("кадры", "frames"), "cut"],
    ["Wan GGUF", "video", "9:16 · 144 × 256 / 288 × 512", "render"],
    ["Piper", "voice", "WAV", "voice"],
    ["Blender", "blend", "3D → MP4", "render"],
    ["Factory ASR", "asr", "MP4 → JSON", "cut"],
    ["FFmpeg", "edit", "MP4 + SRT", "story"],
  ];
  const list = cards.filter(([name, k]) =>
    (name + " " + all[k].node).toLowerCase().includes(q.trim().toLowerCase()),
  );
  return (
    <>
      <p>
        {t(
          "Иллюстрации Factory. Проверка исполнителей и запросы к моделям отключены.",
          "Factory illustrations. No runtime probes or model requests.",
        )}
      </p>
      <label className="searchField">
        <Search />
        {t("Найти модель", "Find model")}
        <input type="search" data-first value={q} onChange={(e) => search(e.target.value)} />
      </label>
      {!list.length && <p>{t("Совпадений нет", "No matches")}</p>}
      {list.map(([name, k, fmt, art]) => (
        <section className="modelCard" key={name}>
          <div>
            {art === "voice" ? (
              <AudioLines />
            ) : (
              <Poster kind={art === "cut" ? "cut" : art === "render" ? "render" : "story"} />
            )}
          </div>
          <span>
            <b>{name}</b>
            <small>
              {all[k].node} · {fmt}
            </small>
            <small>
              {!online || ["art", "blend"].includes(k) ? "UNAVAILABLE" : "NEEDS_SETUP"} ·{" "}
              {t("цена неизвестна", "cost unknown")}
            </small>
            {members.includes(k) && (
              <button onClick={() => edit(k)}>
                {t("Открыть узел", "Open node")}
                <ArrowUpRight />
              </button>
            )}
          </span>
        </section>
      ))}
      <h3>{t("Маршрутизатор Factory", "Factory router")}</h3>
      <p>
        {f.providers?.gateway.state ?? "UNAVAILABLE"} ·{" "}
        {t("Запись в каталоге не подтверждает доступ к API.", "A catalog entry does not verify API access.")}
      </p>
      {f.providers?.roles?.models
        ?.filter((m) => (m.provider + " " + m.label).toLowerCase().includes(q.toLowerCase()))
        .map((m) => (
          <small key={m.provider + "-" + m.id}>
            {m.provider} · {m.label} · {m.status} ·{" "}
            {m.priced
              ? t("есть тариф, расчёта нет", "rate only, no quote")
              : t("цена неизвестна", "cost unknown")}
          </small>
        ))}
      {online && (
        <a href={pathFor(a, "workspace?tab=models")} className="ext" target="_blank" rel="noreferrer">
          {t("Модели в Workspace", "Models in Workspace")}
          <ArrowUpRight />
        </a>
      )}
    </>
  );
}
export function Screens() {
  const { t, files, attachMedia, flow } = useStudio(),
    [error, fail] = useState(""),
    [busy, set] = useState(false);
  const picked = flow.draft.screens ?? [];
  return (
    <fieldset className="shots">
      <legend>{t("Свои снимки экрана", "Owned screenshots")}</legend>
      <p>
        {t(
          "PNG, JPG или WebP до 8 МБ. Превью остаются в памяти вкладки. При повторном открытии выберите файлы заново.",
          "PNG, JPG or WebP up to 8 MB. Previews stay in this tab. Reattach files after reopening.",
        )}
      </p>
      {[1, 2, 3].map((slot) => {
        const proof = picked.find((x) => x.slot === slot),
          url = proof && files[proof.digest];
        return (
          <div key={slot}>
            {url && <img src={url} alt={t("Снимок", "Screenshot") + " " + slot} />}
            <label>
              {t("Сцена", "Shot") + " " + slot}
              <input
                type="file"
                accept="image/png,image/jpeg,image/webp"
                disabled={busy}
                onChange={async (e) => {
                  const file = e.target.files?.[0];
                  e.target.value = "";
                  if (!file) return;
                  set(true);
                  fail("");
                  try {
                    await attachMedia(slot, file);
                  } catch {
                    fail(
                      t(
                        "Файл не прочитан. Проверьте тип и размер.",
                        "Could not read file. Check its type and size.",
                      ),
                    );
                  } finally {
                    set(false);
                  }
                }}
              />
            </label>
            {proof && (
              <>
                <small>
                  {proof.name} · SHA-256 {proof.digest.slice(0, 12)} ·{" "}
                  {url ? "READY" : t("нужен файл", "reattach file")}
                </small>
                <button onClick={() => void attachMedia(slot)}>{t("Убрать", "Remove")}</button>
              </>
            )}
          </div>
        );
      })}
      {error && <p role="alert">{error}</p>}
    </fieldset>
  );
}
